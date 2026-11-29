"""요청 흐름 이벤트. 채팅 화면의 흐름 패널이 "지금 요청이 어느 부품을 지나는지"를 그리는 데 쓴다.

수집기는 요청마다 ContextVar로 켠다(app/llm/usage.py의 사용량 기록과 같은 방식). 꺼져 있으면
(기존 /chat, 평가) step()과 emit()은 아무 일도 하지 않는다. 이벤트는 실제로 그 일이 일어나는
코드 지점에서만 낸다.
"""
from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Callable, Iterator, Literal, Mapping, Sequence

from app.ingest.notify import redact

logger = logging.getLogger(__name__)

Phase = Literal["start", "end", "error"]
DETAIL_MAX_CHARS = 300

# 노드 ID는 화면(frontend/src/flowGraph.ts)의 노드 목록과 같다.
PROVIDER_NODES = {"local": "ollama_chat", "deepseek": "deepseek", "claude": "claude"}
MCP_NODES = {"opendart": "mcp_dart", "pykrx": "mcp_krx"}
TOOL_NODES = {
    "search_disclosures": "t_search",
    "query_ownership_graph": "t_graph",
    "list_recent_disclosures": "t_list",
    "get_financials": "t_fin",
    "web_search": "t_web",
    "calculate": "t_web",
}


def tool_node(name: str) -> str:
    if name in TOOL_NODES:
        return TOOL_NODES[name]
    if name.startswith("dart_"):
        return "t_dart"
    if name.startswith("krx_"):
        return "t_krx"
    return "executor"


@dataclass(frozen=True)
class FlowEvent:
    seq: int
    id: int
    t_ms: int
    phase: Phase
    step: str
    node: str
    frm: str | None
    title: str
    detail: dict[str, str]
    tool: str | None = None

    def to_json(self) -> dict:
        return {
            "seq": self.seq,
            "id": self.id,
            "t_ms": self.t_ms,
            "phase": self.phase,
            "step": self.step,
            "node": self.node,
            "from": self.frm,
            "title": self.title,
            "detail": self.detail,
            "tool": self.tool,
        }


class FlowCancelled(Exception):
    """화면이 연결을 끊어 요청을 멈출 때. 다음 단계가 시작되기 전에 난다."""


class CancelToken(threading.Event):
    """요청을 멈추라는 신호. 스트리밍 엔드포인트가 화면 연결이 끊기면 켠다."""


@dataclass
class _Recorder:
    sink: Callable[[FlowEvent], None]
    secrets: tuple[str, ...]
    cancel: CancelToken | None = None
    started: float = field(default_factory=time.monotonic)
    seq: int = 0
    last_id: int = 0
    # Claude 경로는 트레이스를 읽는 스레드에서도 이벤트를 내므로 번호 매기기를 잠근다.
    lock: threading.Lock = field(default_factory=threading.Lock)

    def clean(self, detail: Mapping[str, object] | None) -> dict[str, str]:
        out: dict[str, str] = {}
        for key, value in (detail or {}).items():
            text = redact(str(value))
            for secret in self.secrets:
                if secret:
                    text = text.replace(secret, "***")
            out[str(key)] = text[:DETAIL_MAX_CHARS]
        return out


_recorder: ContextVar[_Recorder | None] = ContextVar("flow_recorder", default=None)
_parents: ContextVar[tuple[str, ...]] = ContextVar("flow_parents", default=())


@contextmanager
def recording(
    sink: Callable[[FlowEvent], None], secrets: Sequence[str] = (), cancel: CancelToken | None = None
) -> Iterator[None]:
    token = _recorder.set(_Recorder(sink, tuple(secrets), cancel))
    try:
        yield
    finally:
        _recorder.reset(token)


def emit(
    phase: Phase,
    step: str,
    node: str,
    title: str,
    *,
    frm: str | None = None,
    detail: Mapping[str, object] | None = None,
    tool: str | None = None,
    id: int | None = None,
) -> int:
    """이벤트 하나를 낸다. 같은 단계의 start/end를 짝지으려면 돌려받은 id를 다시 넘긴다."""
    rec = _recorder.get()
    if rec is None:
        return 0
    with rec.lock:
        rec.seq += 1
        if id is None:
            rec.last_id += 1
            id = rec.last_id
        event = FlowEvent(
            seq=rec.seq,
            id=id,
            t_ms=int((time.monotonic() - rec.started) * 1000),
            phase=phase,
            step=step,
            node=node,
            frm=frm,
            title=title,
            detail=rec.clean(detail),
            tool=tool,
        )
        # 잠금 안에서 넘겨야 두 스레드(Claude 트레이스 읽기, 요청)의 이벤트가 seq 순서대로 도착한다
        try:
            rec.sink(event)
        except Exception:  # noqa: BLE001 - 흐름 표시가 답변을 막지 않게 한다
            logger.exception("흐름 이벤트 전달 실패")
    return id


class StepHandle:
    def __init__(self) -> None:
        self.result: dict[str, object] = {}

    def done(self, detail: Mapping[str, object]) -> None:
        self.result.update(detail)


@contextmanager
def step(
    step: str,
    node: str,
    title: str,
    *,
    frm: str | None = None,
    detail: Mapping[str, object] | None = None,
    tool: str | None = None,
) -> Iterator[StepHandle]:
    """start를 내고, 블록이 끝나면 걸린 시간과 함께 end를, 예외면 error를 낸다.
    frm을 주지 않으면 지금 열려 있는 가장 안쪽 단계의 노드가 출발점이다."""
    handle = StepHandle()
    rec = _recorder.get()
    if rec is None:
        yield handle
        return
    if rec.cancel is not None and rec.cancel.is_set():
        raise FlowCancelled(title)
    parents = _parents.get()
    source = frm if frm is not None else (parents[-1] if parents else None)
    started = time.monotonic()
    event_id = emit("start", step, node, title, frm=source, detail=detail, tool=tool)
    token = _parents.set(parents + (node,))
    try:
        yield handle
    except BaseException as e:
        _parents.reset(token)
        emit("error", step, node, title, frm=source, tool=tool, id=event_id,
             detail={**handle.result, "오류": type(e).__name__, "걸린 시간": _elapsed(started)})
        raise
    _parents.reset(token)
    emit("end", step, node, title, frm=source, tool=tool, id=event_id,
         detail={**handle.result, "걸린 시간": _elapsed(started)})


def _elapsed(started: float) -> str:
    return f"{time.monotonic() - started:.2f}초"
