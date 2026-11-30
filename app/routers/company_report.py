from __future__ import annotations

import asyncio
import json
import logging
import queue
import threading
from contextvars import copy_context
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse

from app import flow
from app.agent.mcp_pool import secrets_of

from app.dependencies import Container, get_container
from app.ingest.lock import IngestBusyError
from app.models import ChatRequest, ChatResponse, IndexResult, WatchedCompanyDto
from app.watchlist import WATCHLIST

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/api/company-report/watchlist", response_model=list[WatchedCompanyDto])
def watchlist() -> list[WatchedCompanyDto]:
    return [
        WatchedCompanyDto(name=c.name, corpCode=c.corp_code, stockCode=c.stock_code)
        for c in WATCHLIST
    ]


@router.post("/api/company-report/index", response_model=list[IndexResult])
def index(
    bgn_de: str | None = Query(default=None, alias="bgn_de"),
    end_de: str | None = Query(default=None, alias="end_de"),
    container: Container = Depends(get_container),
) -> list[IndexResult]:
    """전 유형 공시를 색인한다. 기간 미지정이면 마지막 성공일 이후분을 이어 받고(성공일 갱신),
    기간을 주면 그 범위만 다시 훑는다(성공일은 건드리지 않음). 다른 수집이 돌고 있으면 409,
    DART 한도 초과 등으로 중단되면 503."""
    if (bgn_de is None) != (end_de is None):
        raise HTTPException(status_code=422, detail="bgn_de와 end_de는 함께 지정해야 합니다.")
    try:
        begin = date.fromisoformat(bgn_de) if bgn_de else None
        end = date.fromisoformat(end_de) if end_de else None
    except ValueError as e:
        raise HTTPException(status_code=422, detail="날짜는 YYYY-MM-DD 형식이어야 합니다.") from e
    try:
        if begin is None:
            summary = container.ingest_runner.run_update()
        else:
            summary = container.ingest_runner.run(begin, end, advance_success_date=False)
    except IngestBusyError as e:
        raise HTTPException(status_code=409, detail=str(e)) from e
    if summary.aborted_reason:
        raise HTTPException(status_code=503, detail=summary.aborted_reason)
    return summary.results


@router.post(
    "/api/company-report/chat", response_model=ChatResponse, response_model_exclude_unset=True
)
def chat(request: ChatRequest, container: Container = Depends(get_container)) -> ChatResponse:
    top_k = 4 if request.topK <= 0 else min(max(request.topK, 1), 20)
    if request.agent:
        if not request.corpCode or not request.corpCode.strip():
            raise HTTPException(status_code=400, detail="corpCode는 필수입니다")
        try:
            return container.agent_service.chat(
                request.question, request.corpCode, request.history, request.provider
            )
        except Exception as e:  # ValueError(JSON/검증 오류 포함)도 내부 문구를 노출하지 않고 502로 보낸다
            logger.exception("에이전트 실행 실패")
            raise HTTPException(status_code=502, detail="에이전트 실행 실패") from e
    try:
        return container.chat_service.chat(
            request.question, request.corpCode, top_k, request.history, request.provider
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


def _sse(kind: str, data: dict) -> str:
    return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


# 스트리밍은 요청마다 스레드를 하나 쓴다. 한꺼번에 몰리면 받지 않는다.
MAX_STREAMS = 8
_STREAM_SLOTS = threading.BoundedSemaphore(MAX_STREAMS)


@router.post("/api/company-report/chat/stream")
async def chat_stream(request: ChatRequest, container: Container = Depends(get_container)) -> StreamingResponse:
    """/chat과 같은 답을 내되, 그동안 지나가는 단계를 흐름 이벤트(event: flow)로 흘린다.
    마지막은 event: answer(ChatResponse) 또는 event: error다. 채팅 화면의 흐름 패널이 쓴다.
    화면이 연결을 끊으면 다음 단계가 시작되기 전에 멈춘다(이미 시작한 LLM 호출은 끝까지 간다)."""
    top_k = 4 if request.topK <= 0 else min(max(request.topK, 1), 20)
    if request.agent and (not request.corpCode or not request.corpCode.strip()):
        raise HTTPException(status_code=400, detail="corpCode는 필수입니다")
    if not _STREAM_SLOTS.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="동시에 처리 중인 질문이 많습니다. 잠시 뒤 다시 보내 주세요")
    items: queue.SimpleQueue = queue.SimpleQueue()
    cancel = flow.CancelToken()
    secrets = secrets_of(container.settings)
    failure = "에이전트 실행 실패" if request.agent else "답변 생성 실패"

    def answer() -> dict:
        if request.agent:
            response = container.agent_service.chat(
                request.question, request.corpCode, request.history, request.provider
            )
        else:
            response = container.chat_service.chat(
                request.question, request.corpCode, top_k, request.history, request.provider
            )
        flow.emit("end", "response", "browser", "응답 반환", frm="router", detail={"출처": len(response.sources)})
        return response.model_dump(exclude_unset=True)

    def work() -> None:
        try:
            with flow.recording(lambda e: items.put(("flow", e.to_json())), secrets, cancel):
                flow.emit("start", "request", "router", "요청 도착", frm="browser",
                          detail={"provider": request.provider or "local", "방식": "에이전트" if request.agent else "기본"})
                try:
                    items.put(("answer", answer()))
                except flow.FlowCancelled:
                    logger.info("화면 연결이 끊겨 답변을 멈췄습니다")
                except ValueError as e:
                    if request.agent:
                        logger.exception("에이전트 실행 실패")
                    items.put(("error", {"detail": failure if request.agent else str(e)}))
                except Exception:  # noqa: BLE001 - 내부 문구(키가 섞일 수 있음)는 화면에 내보내지 않는다
                    logger.exception("스트리밍 답변 실패")
                    items.put(("error", {"detail": failure}))
        finally:
            items.put(None)  # 어떤 경우에도 스트림을 끝낸다
            _STREAM_SLOTS.release()

    # 채팅 서비스는 동기 코드라 스레드에서 돌린다. 수집기(ContextVar)가 보이도록 컨텍스트를 복사한다.
    try:
        threading.Thread(target=copy_context().run, args=(work,), daemon=True).start()
    except BaseException:
        _STREAM_SLOTS.release()
        raise

    async def stream():
        finished = False
        try:
            while (item := await asyncio.to_thread(items.get)) is not None:
                yield _sse(*item)
            finished = True
        finally:
            if not finished:
                cancel.set()  # 화면이 연결을 끊었다

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
    )
