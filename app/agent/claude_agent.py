"""로그인된 `claude` CLI에 우리 MCP 서버를 붙여 도구 호출 에이전트로 실행한다.
도구 호출 기록은 MCP 서버가 JSON Lines로 남기고, 여기서 끝난 뒤 읽는다."""
from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from contextvars import copy_context
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

from app import flow
from app.agent.context import REPO_ROOT
from app.agent.external_mcp import available_external_tools, external_scope, redact_secrets
from app.agent.mcp_pool import secrets_of
from app.agent.tools import TOOL_NAMES
from app.agent.trace import ToolCallRecord, TraceFollower, read_records
from app.config import Settings
from app.llm.claude_cli import parse_cli_json, subscription_env

logger = logging.getLogger(__name__)

MCP_SERVER_NAME = "company"

@dataclass(frozen=True)
class ClaudeAgentResult:
    answer: str
    records: list[ToolCallRecord]


def build_mcp_config(
    corp_code: str, trace_path: Path, max_tool_calls: int, external: bool = False
) -> dict:
    """비밀값은 넣지 않는다. 서버가 repo_settings()로 .env를 직접 읽는다."""
    return {
        "mcpServers": {
            MCP_SERVER_NAME: {
                "command": sys.executable,
                "args": ["-m", "app.agent.mcp_server"],
                "env": {
                    "AGENT_CORP_CODE": corp_code,
                    "AGENT_TRACE_PATH": str(trace_path),
                    "AGENT_MAX_TOOL_CALLS": str(max_tool_calls),
                    "AGENT_EXTERNAL_MCP": "1" if external else "0",
                    "PYTHONPATH": str(REPO_ROOT),
                },
            }
        }
    }


def build_claude_command(
    question: str,
    system_prompt: str,
    model: str,
    mcp_config_path: Path,
    tool_names: Sequence[str] = TOOL_NAMES,
) -> list[str]:
    # 가변 인자 플래그(--allowedTools 등)가 뒤따르는 위치 인자를 삼키지 않도록 질문을 -p 바로 뒤에 둔다.
    return [
        "claude", "-p", question,
        "--system-prompt", system_prompt,
        "--model", model,
        "--output-format", "json",
        "--mcp-config", str(mcp_config_path),
        "--strict-mcp-config",
        # 내장 도구(웹검색 포함)를 전부 끄고, 사용자 설정(훅/플러그인/CLAUDE.md)은 읽지 않는다
        "--tools", "",
        "--setting-sources", "",
        # 가변 인자 플래그라 마지막에 둔다
        "--allowedTools", *[f"mcp__{MCP_SERVER_NAME}__{n}" for n in tool_names],
    ]


def run_claude_agent(
    question: str,
    system_prompt: str,
    corp_code: str,
    settings: Settings,
    runner: Callable = subprocess.run,
) -> ClaudeAgentResult:
    timeout = settings.agent_claude_timeout_seconds
    workdir = Path(tempfile.mkdtemp(prefix="claude-agent-"))
    try:
        trace_path = workdir / "trace.jsonl"
        config_path = workdir / "mcp.json"
        external = settings.agent_external_mcp and external_scope(corp_code) is not None
        config = build_mcp_config(corp_code, trace_path, settings.agent_max_tool_calls, external)
        fd = os.open(config_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(config, f)

        external_names = tuple(t.name for t in available_external_tools(settings.krx_auth_configured)) if external else ()
        command = build_claude_command(
            question, system_prompt, settings.claude_model, config_path, TOOL_NAMES + external_names
        )
        try:
            with flow.step("llm_call", "claude", "Claude CLI 실행", detail={"모델": settings.claude_model}), \
                    _TraceEvents(trace_path):
                completed = runner(
                    command,
                    input="",  # stdin을 닫아 두지 않으면 claude가 파이프 입력을 기다린다
                    capture_output=True,
                    text=True,
                    timeout=timeout,
                    cwd=workdir,
                    env=subscription_env(),
                )
        except FileNotFoundError as e:
            raise RuntimeError("claude CLI 실행 실패 (설치/PATH 확인 필요)") from e
        except subprocess.TimeoutExpired as e:
            raise RuntimeError(f"claude CLI 응답이 {timeout}초 안에 오지 않았습니다") from e

        if completed.returncode != 0:
            stderr = redact_secrets(completed.stderr.strip(), secrets_of(settings))
            raise RuntimeError(f"claude CLI 오류 (exit {completed.returncode}): {stderr}")
        return ClaudeAgentResult(parse_cli_json(completed.stdout), read_records(trace_path))
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


TRACE_POLL_SECONDS = 0.2


class _TraceEvents:
    """CLI가 도는 동안 우리 MCP 서버의 트레이스를 따라 읽어 도구 이벤트로 바꾼다.
    도구는 CLI가 띄운 별도 프로세스(mcp_server.py)에서 실행돼 수집기가 직접 닿지 않기 때문이다."""

    def __init__(self, trace_path: Path) -> None:
        self._follower = TraceFollower(trace_path)
        self._ids: dict[int, tuple[int, str]] = {}
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def __enter__(self) -> "_TraceEvents":
        context = copy_context()  # 수집기(ContextVar)가 스레드에서도 보이게 한다
        self._thread = threading.Thread(target=context.run, args=(self._loop,), daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        self._drain()  # 스레드가 마지막으로 읽은 뒤 생긴 줄
        for seq, (event_id, name) in self._ids.items():
            flow.emit("error", "tool_call", flow.tool_node(name), f"도구 실행 · {name}", frm="mcp_ours",
                      tool=name, id=event_id, detail={"오류": "CLI가 도구 실행 중에 끝났습니다"})
        self._ids.clear()

    def _loop(self) -> None:
        while not self._stop.wait(TRACE_POLL_SECONDS):
            self._drain()

    def _drain(self) -> None:
        # 흐름 표시는 답변을 막지 않는다. 트레이스를 못 읽으면 기록만 하고 넘어간다.
        try:
            self._drain_lines()
        except Exception:  # noqa: BLE001
            logger.exception("트레이스를 흐름 이벤트로 바꾸지 못했습니다")

    def _drain_lines(self) -> None:
        for line in self._follower.poll():
            name = str(line.get("name", ""))
            title = f"도구 실행 · {name}"
            if line.get("phase") == "start":
                event_id = flow.emit("start", "tool_call", flow.tool_node(name), title, frm="mcp_ours", tool=name,
                                     detail={"인자": json.dumps(line.get("arguments", {}), ensure_ascii=False)})
                self._ids[int(line.get("seq", 0))] = (event_id, name)
                continue
            event_id, _ = self._ids.pop(int(line.get("seq", 0)), (None, name))
            flow.emit("end" if line.get("ok") else "error", "tool_call", flow.tool_node(name), title,
                      frm="mcp_ours", tool=name, id=event_id,
                      detail={"ok": line.get("ok"), "결과": str(line.get("result_text", ""))})
