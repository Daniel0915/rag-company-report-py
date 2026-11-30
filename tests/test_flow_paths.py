"""경로별 흐름 이벤트 순서. 노드 순서가 실제 실행 순서와 같아야 패널이 실제를 보여 준다."""
from app import flow
from app.llm.ollama import OllamaReply
from app.models import ChatTurnDto
from app.services.company_chat import CompanyChatService
from app.vector.document import Document
from app.vector.neo4j_store import Neo4jVectorStore

CORP = "00126380"


def _starts(events):
    return [(e.step, e.node, e.frm) for e in events if e.phase == "start"]


class _FlowStore:
    """실제 Neo4jVectorStore처럼 임베딩과 벡터 검색 단계를 낸다."""

    def similarity_search(self, query, top_k, metadata_filter=None):
        with flow.step("embed", "ollama_embed", "질문 임베딩"):
            pass
        with flow.step("vector_search", "neo4j", "벡터 검색"):
            pass
        return [Document(text="본문", metadata={"rcept_no": "1", "pblntf_ty": "D", "section_title": "주주"})]


class _Registry:
    def for_company(self, corp_code):
        return _FlowStore()


class _Graph:
    def expand_retrieved_context(self, *args):
        return []


class _Ollama:
    def generate(self, system_prompt, user_prompt):
        return "NONE" if "Cypher" in user_prompt else "다시 쓴 질문"

    def chat(self, system_prompt, user_prompt):
        return OllamaReply("답변", 100)


def test_basic_path_event_order():
    service = CompanyChatService(_Ollama(), object(), _Registry(), _Graph())
    events = []
    with flow.recording(events.append):
        service.chat("배당금은?", CORP, 4, [ChatTurnDto(role="user", content="안녕")], "local")
    assert _starts(events) == [
        ("service", "chatsvc", "router"),
        ("guard_input", "guard", "chatsvc"),
        ("rewrite", "ollama_chat", "chatsvc"),
        ("embed", "ollama_embed", "chatsvc"),
        ("vector_search", "neo4j", "chatsvc"),
        ("text2cypher", "ollama_chat", "chatsvc"),
        ("vector_cypher", "neo4j", "chatsvc"),
        ("llm_call", "ollama_chat", "chatsvc"),
        ("guard_output", "guard", "chatsvc"),
    ]
    assert all(e.phase != "error" for e in events)


def test_text2cypher_query_runs_as_cypher_step():
    class Ollama(_Ollama):
        def generate(self, system_prompt, user_prompt):
            return "MATCH (c:Company) RETURN c.name" if "Cypher" in user_prompt else "q"

    class Graph(_Graph):
        def run_read_only_query(self, cypher):
            return "삼성전자"

    service = CompanyChatService(Ollama(), object(), _Registry(), Graph())
    events = []
    with flow.recording(events.append):
        service.chat("최대주주는?", CORP, 4, [], "local")
    steps = [s for s, _, _ in _starts(events)]
    assert steps[-3:] == ["cypher", "llm_call", "guard_output"] and "vector_cypher" not in steps


class _Embedding:
    def embed_one(self, text):
        return [0.1] * 3


class _Session:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def run(self, cypher, **params):
        return []


class _Driver:
    def session(self, **kwargs):
        return _Session()


def test_vector_store_emits_embed_and_search():
    store = Neo4jVectorStore(
        driver=_Driver(), embedding_client=_Embedding(), label="L", index_name="i",
        embedding_dimension=3, constraint_name="c",
    )
    events = []
    with flow.recording(events.append):
        store.similarity_search("q", top_k=4)
    assert [(s, n) for s, n, _ in _starts(events)] == [("embed", "ollama_embed"), ("vector_search", "neo4j")]


# ---------- 에이전트 경로 ----------
import os
import sys
from pathlib import Path

from app.agent.executor import ToolExecutor
from app.agent.external_mcp import build_external_tools, external_scope
from app.agent.loop import ModelStep, ToolCall, run_tool_loop
from app.agent.mcp_pool import ExternalMcpPool
from app.agent.tools import ToolResult, ToolSpec, build_tools


class _ScriptedModel:
    node = "deepseek"

    def __init__(self, steps):
        self._steps = list(steps)

    def step(self, messages, tools, allow_tools=True):
        return self._steps.pop(0)


class _FlowCaller:
    """외부 MCP 풀 대신. 실제 풀처럼 mcp_call 단계를 낸다."""

    def call(self, server, tool, arguments):
        with flow.step("mcp_call", flow.MCP_NODES[server], f"tools/call {tool}"):
            return '{"data":[{"종가":180900}]}', False


def test_agent_path_event_order():
    specs = [s for s in build_external_tools(_FlowCaller(), external_scope(CORP), []) if s.name == "krx_stock_price"]
    executor = ToolExecutor(specs, max_calls=6)
    model = _ScriptedModel([
        ModelStep("", [ToolCall("krx_stock_price", {"start_date": "2026-11-20", "end_date": "2026-11-20"})]),
        ModelStep("종가는 180,900원", []),
    ])
    events = []
    with flow.recording(events.append):
        with flow.step("service", "agentsvc", "에이전트 경로", frm="router"):
            run_tool_loop(model, executor, "sys", "종가?")
    assert _starts(events) == [
        ("service", "agentsvc", "router"),
        ("llm_call", "deepseek", "agentsvc"),
        ("tool_call", "t_krx", "executor"),
        ("mcp_call", "mcp_krx", "t_krx"),
        ("llm_call", "deepseek", "agentsvc"),
    ]
    tool_end = next(e for e in events if e.step == "tool_call" and e.phase == "end")
    assert tool_end.tool == "krx_stock_price" and tool_end.detail["ok"] == "True"


def test_search_tool_substeps_come_from_tool_node():
    from test_agent_tools import FakeChat, _doc, fake_ctx

    class ChatWithStore(FakeChat):
        def retrieve(self, *a, **k):
            return _FlowStore().similarity_search("q", 4)

    executor = ToolExecutor(build_tools(fake_ctx(chat=ChatWithStore([_doc(1)]))), max_calls=6)
    events = []
    with flow.recording(events.append):
        executor.execute("search_disclosures", {"query": "배당"})
    assert _starts(events) == [
        ("tool_call", "t_search", "executor"),
        ("embed", "ollama_embed", "t_search"),
        ("vector_search", "neo4j", "t_search"),
    ]


def test_tool_external_calls_have_their_own_steps():
    from test_agent_tools import fake_ctx

    executor = ToolExecutor(build_tools(fake_ctx()), max_calls=6)
    events = []
    with flow.recording(events.append):
        executor.execute("get_financials", {"year": 2025, "report": "annual"})
        executor.execute("web_search", {"query": "삼성전자 뉴스"})
        executor.execute("list_recent_disclosures", {"since": "2026-01-01"})
    nodes = [(s, n) for s, n, _ in _starts(events)]
    assert ("external_call", "dartapi") in nodes and ("external_call", "tavily") in nodes
    assert ("cypher", "neo4j") in nodes


def test_rejected_tool_call_still_emits():
    executor = ToolExecutor([], max_calls=6)
    events = []
    with flow.recording(events.append):
        executor.execute("nope", {})
    assert [(e.phase, e.node) for e in events] == [("start", "executor"), ("end", "executor")]
    assert events[1].detail["ok"] == "False"


def test_pool_emits_mcp_start_once_then_calls():
    fake = [sys.executable, str(Path(__file__).parent / "fixtures" / "fake_mcp_server.py")]
    pool = ExternalMcpPool({"opendart": fake}, {"opendart": {"PATH": os.environ["PATH"]}}, 10, [])
    events = []
    try:
        with flow.recording(events.append):
            pool.call("opendart", "echo", {"a": 1})
            pool.call("opendart", "echo", {"a": 2})
    finally:
        pool.close()
    starts = [(s, n) for s, n, _ in _starts(events)]
    assert starts == [("mcp_start", "mcp_dart"), ("mcp_call", "mcp_dart"), ("mcp_call", "mcp_dart")]


# ---------- Claude 경로 (트레이스 따라 읽기) ----------
import json
import subprocess

from app.agent.claude_agent import run_claude_agent
from app.agent.trace import TraceFollower, append_start, read_records
from app.config import Settings


def test_read_records_skips_start_lines(tmp_path):
    path = tmp_path / "t.jsonl"
    append_start(path, 1, "calculate", {"expression": "1+1"})
    path.open("a").write(json.dumps({"seq": 1, "name": "calculate", "arguments": {}, "ok": True, "result_text": "2", "sources": []}) + "\n")
    assert [r.name for r in read_records(path)] == ["calculate"]


def test_executor_writes_start_then_end(tmp_path):
    path = tmp_path / "t.jsonl"
    spec = ToolSpec("calculate", "", {"type": "object", "properties": {}}, lambda a: ToolResult(True, "2"))
    ToolExecutor([spec], max_calls=6, trace_path=path).execute("calculate", {})
    lines = [json.loads(l) for l in path.read_text().splitlines()]
    assert lines[0]["phase"] == "start" and "phase" not in lines[1] and lines[1]["ok"] is True


def test_trace_follower_returns_only_new_complete_lines(tmp_path):
    path = tmp_path / "t.jsonl"
    follower = TraceFollower(path)
    assert follower.poll() == []
    path.write_text('{"phase": "start", "seq": 1, "name": "a"}\n{"seq": 1, "na')
    assert [l["seq"] for l in follower.poll()] == [1]
    with path.open("a") as f:
        f.write('me": "a", "ok": true}\n')
    assert follower.poll() == [{"seq": 1, "name": "a", "ok": True}]
    assert follower.poll() == []


def _claude_runner(lines):
    def runner(command, **kwargs):
        cfg = json.loads(Path(command[command.index("--mcp-config") + 1]).read_text())
        trace = cfg["mcpServers"]["company"]["env"]["AGENT_TRACE_PATH"]
        with open(trace, "a", encoding="utf-8") as f:
            for line in lines:
                f.write(json.dumps(line, ensure_ascii=False) + "\n")
        return subprocess.CompletedProcess(command, 0, '{"result": "답", "is_error": false}', "")
    return runner


def test_claude_agent_emits_tool_events_from_trace():
    lines = [
        {"phase": "start", "seq": 1, "name": "krx_stock_price", "arguments": {"start_date": "2026-11-20"}},
        {"seq": 1, "name": "krx_stock_price", "arguments": {}, "ok": True, "result_text": "종가 180900", "sources": []},
    ]
    events = []
    with flow.recording(events.append):
        run_claude_agent("q", "sys", CORP, Settings(_env_file=None), runner=_claude_runner(lines))
    got = [(e.phase, e.step, e.node, e.frm) for e in events]
    assert ("start", "llm_call", "claude", None) in got
    assert ("start", "tool_call", "t_krx", "mcp_ours") in got and ("end", "tool_call", "t_krx", "mcp_ours") in got
    start = next(e for e in events if e.step == "tool_call" and e.phase == "start")
    end = next(e for e in events if e.step == "tool_call" and e.phase == "end")
    assert start.id == end.id and end.tool == "krx_stock_price"


def test_claude_agent_closes_unfinished_tool_as_error():
    lines = [{"phase": "start", "seq": 1, "name": "search_disclosures", "arguments": {}}]
    events = []
    with flow.recording(events.append):
        run_claude_agent("q", "sys", CORP, Settings(_env_file=None), runner=_claude_runner(lines))
    tool = [(e.phase, e.node) for e in events if e.step == "tool_call"]
    assert tool == [("start", "t_search"), ("error", "t_search")]


def test_tool_result_secret_on_truncation_boundary_is_hidden():
    secret = "SECRETKEY1234567890"
    text = "x" * 190 + secret  # 200자 경계에 걸친다
    spec = ToolSpec("calculate", "", {"type": "object", "properties": {}}, lambda a: ToolResult(True, text))
    events = []
    with flow.recording(events.append, [secret]):
        ToolExecutor([spec], max_calls=6).execute("calculate", {})
    end = next(e for e in events if e.phase == "end")
    assert "SECRETKEY" not in end.detail["결과"]


def test_claude_trace_parse_error_does_not_fail_answer():
    def runner(command, **kwargs):
        cfg = json.loads(Path(command[command.index("--mcp-config") + 1]).read_text())
        with open(cfg["mcpServers"]["company"]["env"]["AGENT_TRACE_PATH"], "a") as f:
            f.write("{not json\n")
        return subprocess.CompletedProcess(command, 0, '{"result": "답", "is_error": false}', "")

    with flow.recording(lambda e: None):
        result = run_claude_agent("q", "sys", CORP, Settings(_env_file=None), runner=runner)
    assert result.answer == "답"
