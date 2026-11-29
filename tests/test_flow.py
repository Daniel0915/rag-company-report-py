import pytest

from app import flow


def _record(secrets=()):
    events = []
    return events, flow.recording(events.append, secrets)


def test_noop_without_recording():
    with flow.step("embed", "ollama_embed", "질문 임베딩") as s:
        s.done({"a": 1})
    assert flow.emit("start", "request", "router", "요청 도착") == 0


def test_step_emits_start_and_end_with_duration():
    events, rec = _record()
    with rec:
        with flow.step("vector_search", "neo4j", "벡터 검색", frm="chatsvc", detail={"top_k": 4}) as s:
            s.done({"섹션": "6. 배당에 관한 사항"})
    start, end = events
    assert (start.phase, start.step, start.node, start.frm, start.seq) == ("start", "vector_search", "neo4j", "chatsvc", 1)
    assert start.detail == {"top_k": "4"}
    assert end.phase == "end" and end.id == start.id and end.seq == 2
    assert end.detail["섹션"] == "6. 배당에 관한 사항" and end.detail["걸린 시간"].endswith("초")
    assert end.t_ms >= start.t_ms >= 0


def test_step_error_emits_error_and_reraises():
    events, rec = _record()
    with rec, pytest.raises(ValueError):
        with flow.step("llm_call", "deepseek", "답변 생성"):
            raise ValueError("boom")
    assert [e.phase for e in events] == ["start", "error"]
    assert events[1].detail["오류"] == "ValueError"


def test_nested_step_uses_parent_node_as_from():
    events, rec = _record()
    with rec:
        with flow.step("tool_call", "t_search", "도구 실행", frm="executor"):
            with flow.step("embed", "ollama_embed", "질문 임베딩"):
                pass
        with flow.step("embed", "ollama_embed", "질문 임베딩"):
            pass
    starts = [e for e in events if e.phase == "start"]
    assert [(e.node, e.frm) for e in starts] == [
        ("t_search", "executor"),
        ("ollama_embed", "t_search"),
        ("ollama_embed", None),
    ]


def test_detail_is_truncated_and_redacted():
    events, rec = _record(secrets=["K123"])
    with rec:
        flow.emit("start", "tool_call", "t_dart", "도구", detail={"긴 값": "x" * 500, "url": "a?crtfc_key=K123&b=1", "키": "K123"})
    detail = events[0].detail
    assert len(detail["긴 값"]) == 300
    assert "K123" not in detail["url"] and "K123" not in detail["키"] and "***" in detail["키"]


def test_sink_failure_does_not_break_step():
    def broken(event):
        raise RuntimeError("sink down")

    with flow.recording(broken):
        with flow.step("embed", "ollama_embed", "질문 임베딩"):
            value = 42
    assert value == 42


def test_emit_reuses_given_id_for_paired_events():
    events, rec = _record()
    with rec:
        i = flow.emit("start", "tool_call", "t_krx", "도구", frm="mcp_ours", tool="krx_stock_price")
        flow.emit("end", "tool_call", "t_krx", "도구", frm="mcp_ours", tool="krx_stock_price", id=i)
    assert events[0].id == events[1].id == i and events[1].tool == "krx_stock_price"


def test_tool_node_mapping():
    assert flow.tool_node("search_disclosures") == "t_search"
    assert flow.tool_node("list_recent_disclosures") == "t_list"
    assert flow.tool_node("dart_dividend") == "t_dart"
    assert flow.tool_node("krx_market_cap") == "t_krx"
    assert flow.tool_node("calculate") == "t_web"
    assert flow.tool_node("unknown") == "executor"


def test_to_json_uses_from_key():
    events, rec = _record()
    with rec:
        flow.emit("start", "request", "router", "요청 도착", frm="browser")
    data = events[0].to_json()
    assert data["from"] == "browser" and "frm" not in data
    assert set(data) == {"seq", "id", "t_ms", "phase", "step", "node", "from", "title", "detail", "tool"}


def test_cancel_stops_at_next_step():
    events = []
    cancel = flow.CancelToken()
    with flow.recording(events.append, cancel=cancel):
        with flow.step("embed", "ollama_embed", "질문 임베딩"):
            pass
        cancel.set()
        with pytest.raises(flow.FlowCancelled):
            with flow.step("llm_call", "deepseek", "답변 생성"):
                raise AssertionError("취소 뒤에는 실행되면 안 된다")
    assert [(e.step, e.phase) for e in events] == [("embed", "start"), ("embed", "end")]


def test_sink_is_called_in_seq_order_across_threads():
    import threading

    events = []
    with flow.recording(events.append):
        workers = [threading.Thread(target=__import__("contextvars").copy_context().run,
                                    args=(lambda: [flow.emit("start", "x", "n", "t") for _ in range(200)],))
                   for _ in range(4)]
        for w in workers:
            w.start()
        for w in workers:
            w.join()
    assert [e.seq for e in events] == sorted(e.seq for e in events)
