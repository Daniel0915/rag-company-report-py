# 실시간 요청 흐름 패널 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 메인 채팅 화면 오른쪽에, 질문이 지나가는 부품(라우터, 서비스, LLM, 도구, MCP 서버, DB, 외부 API)을 실시간으로 켜 주는 흐름 패널을 붙인다.

**Architecture:** 서버는 실제 실행 지점에서 `app/flow.py`의 `step()`으로 흐름 이벤트를 낸다. 수집기는 `ContextVar`로 요청마다 켠다. 새 엔드포인트 `POST /api/company-report/chat/stream`이 이벤트를 SSE로 흘리고 마지막에 답변을 보낸다. 화면 원본(Vue)을 이 저장소 `frontend/`로 옮기고, `FlowPanel.vue`가 시안(`static/prototype-flow.html`)의 실시간 화면을 그린다.

**Tech Stack:** FastAPI `StreamingResponse`, `contextvars`, Vue 3 + Vite 5 + TypeScript, ego-browser.

**Spec:** `docs/superpowers/specs/2026-11-29-live-request-flow-design.md`

## Global Constraints

- 기존 `POST /api/company-report/chat` 응답, 평가(`app/eval`), 트레이스의 `ToolCallRecord` 형식은 바뀌지 않는다.
- 수집기가 꺼져 있으면 `flow` 함수는 아무 일도 하지 않는다.
- 이벤트 `detail` 값은 문자열이고 300자 이하이며 `redact_secrets`를 거친다. 도구 결과는 앞 200자만 넣는다.
- 흐름 표시가 실패해도 답변은 나간다.
- Claude는 구독 CLI로만 쓴다.
- 화면: Vue 3, Vite 5, TypeScript. 새 npm 의존성을 넣지 않는다. 노드 그림은 SVG로 직접 그린다.
- 노드 표기는 한글 이름 + `(영어)` + 종류 표시, 영역은 점선 상자(시안과 같음).
- 작업 브랜치 `feat/live-flow`(워크트리 `.claude/worktrees/live-flow`)는 `feat/external-mcp`에서 갈라진다.
- 코드 주석과 화면 문구는 한국어로 쓴다.

## Review Focus

1. 에이전트 도구 안에서 다시 벡터 검색이 일어날 때(`search_disclosures`), 하위 이벤트의 `from`이 `chatsvc`가 아니라 `t_search`여야 한다. (Task 2, Task 4 테스트)
2. 스트림 도중 서비스가 예외를 내면 `event: error` 한 번으로 끝나야 한다. 연결이 매달리면 안 된다. (Task 6 테스트)
3. 도구 인자나 오류 문구에 DART 키가 섞여도 브라우저로 가는 이벤트에는 `***`로 나가야 한다. (Task 2 테스트)
4. Claude 트레이스에 `start` 줄만 있고 `end` 줄이 없는 채로 CLI가 끝나면(도구 실행 중 CLI 종료), 그 단계는 `error`로 닫혀야 한다. 화면이 계속 "진행 중"이면 안 된다. (Task 5 테스트)
5. 스트림 엔드포인트가 없는 서버(404)에서는 화면이 기존 `/chat`으로 한 번 다시 보내 답을 받아야 한다. 스트림이 시작된 뒤 끊기면 다시 보내지 않는다. (Task 7 확인)

---

### Task 0: 작업 공간

- [ ] `feat/external-mcp`에서 `feat/live-flow` 브랜치와 워크트리 `.claude/worktrees/live-flow`를 만든다. `.env`를 복사하고(권한 600) `uv sync --extra dev`를 실행한다.
- [ ] `uv run pytest -q -p no:warnings`를 실행한다. 기대: 345 passed, 3 skipped.

---

### Task 1: 화면 원본 옮기기

**Files:**
- Create: `frontend/` (`~/git/rag-company-report/frontend`에서 `node_modules`, `dist`, `*.tsbuildinfo`, `vite.config.js`, `vite.config.d.ts`를 뺀 복사본)
- Modify: `frontend/vite.config.ts` (`outDir`를 `../static`으로)
- Modify: `frontend/src/api.ts`, `frontend/src/components/ChatPanel.vue` (DeepSeek, 답변 방식)
- Modify: `.gitignore` (`frontend/node_modules/`, `frontend/*.tsbuildinfo`)
- Modify: `static/` (빌드 결과)

**Interfaces:**
- Produces: `type ChatProvider = "local" | "deepseek" | "claude"`. `sendChatMessage(question, corpCode, history, topK, provider, agent: boolean)`는 본문에 `agent`를 싣는다.

- [ ] **Step 1:** 복사하고 `vite.config.ts`의 `outDir`를 `fileURLToPath(new URL("../static", import.meta.url))`로 바꾼다. 출처 커밋(`~/git/rag-company-report`의 `21e0509`)을 커밋 메시지에 적는다. `static/prototype-flow.html`은 빌드 때 지워진다. 시안은 `docs/prototypes/prototype-flow.html`로 옮겨 둔다.
- [ ] **Step 2:** 기능을 옮긴다.
  - Gemini 버튼을 DeepSeek 버튼(`provider = 'deepseek'`)으로 바꾼다.
  - 답변 모델 아래에 답변 방식 토글을 더한다. 버튼은 "기본"과 "에이전트 (도구 사용)" 두 개이고, `agent` ref의 기본값은 `false`다.
  - `sendChatMessage`에 `agent`를 넘긴다.
  - 문구와 버튼 모양은 지금 `static/assets` 화면과 같게 한다. 확인은 Step 4에서 한다.
- [ ] **Step 3:** `cd frontend && npm ci && npm run build`를 실행한다. 기대: `vue-tsc` 오류 0, `static/index.html`, `static/admin.html`, `static/assets/*` 생성.
- [ ] **Step 4:** 서버를 띄우고 ego-browser로 확인한다.
  - 메인 화면에 기업 목록, 답변 모델 3개(로컬·DeepSeek·Claude), 답변 방식 토글이 보인다.
  - DeepSeek와 에이전트로 "2025년 주당 배당금은?"을 보내면 답과 출처가 나온다. 요청 본문에 `"agent":true`가 실린다.
  - 관리자 화면이 열린다.
- [ ] **Step 5:** README에 "화면 빌드" 절을 더한다(`cd frontend && npm ci && npm run build`, 원본은 이 저장소 `frontend/`). 커밋: `feat(frontend): 화면 원본을 이 저장소로 옮기고 DeepSeek·답변 방식을 원본에 반영`.

---

### Task 2: 흐름 이벤트 수집기

**Files:**
- Create: `app/flow.py`
- Test: `tests/test_flow.py`

**Interfaces:**
- Produces:
  - `FlowEvent(seq: int, id: int, t_ms: int, phase: Literal["start","end","error"], step: str, node: str, frm: str | None, title: str, detail: dict[str, str], tool: str | None = None)` (frozen dataclass). `to_json() -> dict`는 `frm`을 `"from"` 키로 내보낸다.
  - `recording(sink: Callable[[FlowEvent], None], secrets: Sequence[str] = ()) -> ContextManager[None]`
  - `step(step: str, node: str, title: str, *, frm: str | None = None, detail: Mapping[str, object] | None = None, tool: str | None = None) -> ContextManager[StepHandle]`. `StepHandle.done(detail: Mapping[str, object]) -> None`은 `end` 이벤트에 붙을 결과를 더한다.
  - `emit(phase, step, node, title, *, frm=None, detail=None, tool=None, id: int | None = None) -> int`. 한 번에 이벤트 하나를 낸다. `id`가 없으면 새로 받는다. 받은 `id`를 돌려준다.
  - `TOOL_NODES: dict[str, str]`, `tool_node(name: str) -> str`, `MCP_NODES = {"opendart": "mcp_dart", "pykrx": "mcp_krx"}`, `PROVIDER_NODES = {"local": "ollama_chat", "deepseek": "deepseek", "claude": "claude"}`

**동작:**
- `frm`을 주지 않으면 지금 열려 있는 가장 안쪽 `step`의 `node`가 `frm`이 된다. 부모 스택도 `ContextVar`로 둔다.
- `end` 이벤트의 `detail`에는 `"걸린 시간": "0.42초"`가 붙는다.
- 블록에서 예외가 나면 `phase="error"`와 `"오류": 예외 클래스 이름`을 내고 예외를 그대로 올린다.
- `sink`에서 예외가 나면 삼키고 기록만 한다. 흐름이 답변을 막지 않는다.
- `TOOL_NODES` 표:
  - `search_disclosures` → `t_search`
  - `query_ownership_graph` → `t_graph`
  - `list_recent_disclosures` → `t_list`
  - `get_financials` → `t_fin`
  - `web_search`, `calculate` → `t_web`
  - `dart_` 접두어 → `t_dart`, `krx_` 접두어 → `t_krx`
  - 모르는 이름 → `executor`

- [ ] **Step 1: 실패하는 테스트를 쓴다.**
  - `test_noop_without_recording`
  - `test_step_emits_start_and_end_with_duration`
  - `test_step_error_emits_error_and_reraises`
  - `test_nested_step_uses_parent_node_as_from`
  - `test_detail_is_truncated_and_redacted`: 값 500자는 300자로 잘리고, `crtfc_key=K`와 secrets의 `K`는 `***`가 된다.
  - `test_sink_failure_does_not_break_step`
  - `test_tool_node_mapping`: `dart_dividend`는 `t_dart`, `krx_market_cap`은 `t_krx`, `unknown`은 `executor`다.
  - `test_to_json_uses_from_key`
- [ ] **Step 2:** `uv run pytest tests/test_flow.py -q`를 실행한다. 기대: import 오류로 FAIL.
- [ ] **Step 3:** 구현한다.
- [ ] **Step 4:** 다시 실행한다. 기대: PASS. 전체 `uv run pytest -q -p no:warnings`도 통과한다.
- [ ] **Step 5:** 커밋: `feat(flow): 요청 흐름 이벤트 수집기`.

---

### Task 3: 기본 경로에 이벤트 넣기

**Files:**
- Modify: `app/services/company_chat.py`, `app/vector/neo4j_store.py`
- Test: `tests/test_flow_paths.py`

**Interfaces:**
- Consumes: Task 2의 `step`, `PROVIDER_NODES`.

**이벤트 지점:**
- `CompanyChatService.chat` 전체: `step("service", "chatsvc", "기본 경로", frm="router")`.
- 대화 기록이 있을 때 `rewrite_query`: `step("rewrite", PROVIDER_NODES[llm], "질문 다시 쓰기")`.
- `Neo4jVectorStore.similarity_search`:
  - `embed_one`: `step("embed", "ollama_embed", "질문 임베딩")`.
  - 벡터 쿼리: `step("vector_search", "neo4j", "벡터 검색")`. 결과에는 `top_k`와 섹션 제목 앞 3개를 남긴다.
  - 부모가 `chatsvc`든 `t_search`든 `frm`은 부모 스택에서 정해진다.
- `_generate_graph_query`: `step("text2cypher", PROVIDER_NODES[llm], "Text2Cypher 판단")`. 결과는 `"NONE"` 또는 Cypher 앞 200자다.
- `run_read_only_query`: `step("cypher", "neo4j", "Cypher 실행")`. VectorCypher 확장은 `step("vector_cypher", "neo4j", "그래프 확장 (VectorCypher)")`.
- `answer`의 최종 LLM 호출: `step("llm_call", PROVIDER_NODES[llm], "답변 생성")`. local이면 결과에 입력 토큰 수를 남긴다.

- [ ] **Step 1: 실패하는 테스트를 쓴다.** `test_basic_path_event_order`: 가짜 Ollama, 가짜 store(실제 `Neo4jVectorStore` 대신 `similarity_search`가 step을 내는 가짜), 가짜 그래프로 `chat`을 실행한다. `start` 이벤트의 `(step, node, from)` 목록이 다음과 같아야 한다.
  ```python
  [("service","chatsvc","router"), ("embed","ollama_embed","chatsvc"), ("vector_search","neo4j","chatsvc"),
   ("text2cypher","ollama_chat","chatsvc"), ("vector_cypher","neo4j","chatsvc"), ("llm_call","ollama_chat","chatsvc")]
  ```
  Text2Cypher 응답은 `NONE`으로 한다. 실제 `Neo4jVectorStore.similarity_search`가 `embed`/`vector_search`를 내는지는 가짜 드라이버와 가짜 임베딩으로 따로 확인한다(`test_vector_store_emits_embed_and_search`).
- [ ] **Step 2:** 실행한다. 기대: FAIL.
- [ ] **Step 3:** 구현한다.
- [ ] **Step 4:** 전체 테스트를 실행한다. 기대: PASS.
- [ ] **Step 5:** 커밋: `feat(flow): 기본 경로의 흐름 이벤트`.

---

### Task 4: 에이전트 경로와 외부 MCP에 이벤트 넣기

**Files:**
- Modify: `app/agent/service.py`, `app/agent/loop.py`, `app/agent/executor.py`, `app/agent/tools.py`, `app/agent/mcp_pool.py`
- Test: `tests/test_flow_paths.py`

**Interfaces:**
- Produces: `OllamaStepModel.node = "ollama_chat"`, `OpenAIStepModel.node = "deepseek"`. `StepModel` 프로토콜에 `node: str`가 생긴다.

**이벤트 지점:**
- `AgentService.run` 전체: `step("service", "agentsvc", "에이전트 경로", frm="router")`. 결과에 도구 개수를 남긴다.
- `run_tool_loop`의 `call_model`: `step("llm_call", model.node, f"모델 호출 #{n}")`. 결과는 고른 도구 이름 목록 또는 `"최종 답변"`이다.
- `ToolExecutor.execute`: `step("tool_call", tool_node(name), f"도구 실행 · {name}", frm="executor", tool=name)`. `detail`에는 인자(JSON 앞 300자)를 넣고, 결과에는 `ok`와 결과 앞 200자를 남긴다. 거절된 호출(인자 오류, 한도, 반복)도 이벤트를 내고 `ok=false`로 남긴다.
- `tools.py`:
  - `get_financials`: DART 호출을 `step("external_call", "dartapi", "DART 주요계정 조회")`로 감싼다.
  - `web_search`: `step("external_call", "tavily", "웹 검색")`.
  - `query_ownership_graph`, `list_recent_disclosures`: `step("cypher", "neo4j", "Cypher 실행")`.
- `ExternalMcpPool.call`:
  - 그 서버의 세션이 아직 없으면 `_session`을 `step("mcp_start", MCP_NODES[server], "MCP 서버 띄우기", detail={"명령": " ".join(command)})`로 감싼다.
  - `portal.call`은 `step("mcp_call", MCP_NODES[server], f"tools/call {tool}", detail={"인자": arguments})`로 감싼다.

- [ ] **Step 1: 실패하는 테스트를 쓴다.**
  - `test_agent_path_event_order`: 가짜 StepModel(`node="deepseek"`)이 첫 호출에 `krx_stock_price`, 둘째에 최종 답을 낸다. `krx_stock_price` 도구는 가짜 caller로 감싼 실제 `build_external_tools` 스펙이다. 가짜 caller는 `flow.step("mcp_call","mcp_krx",...)`을 내는 가짜 풀이다. `start` 이벤트의 `(step, node, from)` 목록이 다음과 같아야 한다.
    ```python
    [("service","agentsvc","router"), ("llm_call","deepseek","agentsvc"), ("tool_call","t_krx","executor"),
     ("mcp_call","mcp_krx","t_krx"), ("llm_call","deepseek","agentsvc")]
    ```
  - `test_search_tool_substeps_come_from_tool_node`: `search_disclosures` 실행 중의 `embed`/`vector_search`는 `from="t_search"`다.
  - `test_rejected_tool_call_still_emits`: 모르는 도구 이름은 `tool_call`의 `end`에 `ok=false`가 남는다.
  - `test_pool_emits_mcp_start_once_then_calls`: 가짜 MCP 서버(`tests/fixtures/fake_mcp_server.py`)로 `echo`를 두 번 부르면 `mcp_start` 1번, `mcp_call` 2번이 나온다.
- [ ] **Step 2:** 실행한다. 기대: FAIL.
- [ ] **Step 3:** 구현한다.
- [ ] **Step 4:** 전체 테스트를 실행한다. 기대: PASS.
- [ ] **Step 5:** 커밋: `feat(flow): 에이전트 경로와 외부 MCP의 흐름 이벤트`.

---

### Task 5: Claude 경로 (트레이스 따라 읽기)

**Files:**
- Modify: `app/agent/trace.py`, `app/agent/executor.py`, `app/agent/claude_agent.py`
- Test: `tests/test_agent_claude.py`, `tests/test_flow_paths.py`

**Interfaces:**
- Produces:
  - `append_start(path, seq: int, name: str, arguments: dict) -> None`는 `{"phase": "start", "seq", "name", "arguments"}` 한 줄을 쓴다.
  - `read_records(path)`는 `phase`가 `"start"`인 줄을 건너뛴다. 기존 줄에는 `phase`가 없다.
  - `TraceFollower(path, poll_seconds=0.2)`: `poll() -> list[dict]`는 지난번 이후 새로 생긴 완전한 줄을 돌려준다. `close_open() -> list[int]`는 `end`가 오지 않은 `seq` 목록을 돌려준다.

**동작:**
- `ToolExecutor.execute`는 `trace_path`가 있으면 실행 전에 `append_start`를 쓴다.
- `run_claude_agent`의 동작:
  - CLI 실행 전체를 `step("llm_call", "claude", "Claude CLI 실행")`로 감싼다.
  - CLI가 도는 동안 별도 스레드가 `TraceFollower.poll()`을 반복한다. 스레드는 `copy_context().run`으로 띄워 수집기가 닿게 한다.
  - `start` 줄은 `emit("start", "tool_call", tool_node(name), …, frm="mcp_ours", tool=name)`로 낸다. 트레이스 `seq`에서 받은 id로 짝을 기억한다.
  - `end` 줄은 같은 id로 `ok`면 `end`, 아니면 `error`를 낸다. `detail`에는 결과 앞 200자를 넣는다.
  - CLI가 끝나면 마지막으로 한 번 더 읽는다. `end`가 없는 단계는 `error`(`"오류": "CLI가 도구 실행 중에 끝났습니다"`)로 닫는다.
- 트레이스 파일 경로는 지금처럼 실행마다 임시 폴더에 만든다.

- [ ] **Step 1: 실패하는 테스트를 쓴다.**
  - `test_read_records_skips_start_lines`
  - `test_executor_writes_start_then_end`
  - `test_trace_follower_returns_only_new_complete_lines`: 줄바꿈이 없는 마지막 줄은 다음 poll로 미룬다.
  - `test_claude_agent_emits_tool_events_from_trace`: runner가 트레이스에 `start`, `end`를 쓰고 끝난다. `(phase, step, node, from)` 목록에 `("start","tool_call","t_krx","mcp_ours")`와 `("end","tool_call","t_krx","mcp_ours")`가 있다.
  - `test_claude_agent_closes_unfinished_tool_as_error`: `start`만 쓰고 끝나면 그 단계에 `error` 이벤트가 나온다.
- [ ] **Step 2:** 실행한다. 기대: FAIL.
- [ ] **Step 3:** 구현한다.
- [ ] **Step 4:** 전체 테스트를 실행한다. 기대: PASS. 기존 Claude 테스트도 그대로 통과한다.
- [ ] **Step 5:** 커밋: `feat(flow): Claude 경로는 트레이스를 따라 읽어 도구 이벤트를 낸다`.

---

### Task 6: 스트리밍 엔드포인트

**Files:**
- Modify: `app/routers/company_report.py`
- Test: `tests/test_company_report_router.py`

**Interfaces:**
- Consumes: Task 2의 `recording`, `emit`. `app.agent.mcp_pool.secrets_of`.
- Produces: `POST /api/company-report/chat/stream`. 응답은 `text/event-stream`이다. 이벤트는 `event: flow` + `data: <FlowEvent.to_json()>`, 마지막은 `event: answer` + `data: <ChatResponse JSON>` 또는 `event: error` + `data: {"detail": "..."}`다.

**동작:**
- 검증은 기존 `/chat`과 같다. 에이전트에서 `corpCode`가 비면 400 응답이다. 이때는 스트림을 시작하지 않는다.
- 작업 스레드는 `copy_context().run`으로 띄운다. 그 안에서 `recording(queue.put, secrets_of(settings))`를 켜고 다음을 순서대로 한다.
  1. `emit("start","request","router","요청 도착", frm="browser")`
  2. 기존 `chat_service.chat` 또는 `agent_service.chat` 호출
  3. `emit("end","response","browser","응답 반환", frm="router")`
- 비동기 생성기는 `await asyncio.to_thread(queue.get)`로 이벤트를 꺼내 내보낸다. 작업이 끝나면 끝 표시를 받고 닫는다.
- 오류 문구는 기존 `/chat`과 같다. 에이전트 예외는 `"에이전트 실행 실패"`, `ValueError`는 그 문구다.

- [ ] **Step 1: 실패하는 테스트를 쓴다.** 서비스는 `flow.step`을 하나 내고 답하는 가짜다.
  - `test_chat_stream_emits_flow_then_answer`: `event: flow`가 1개 이상, 마지막이 `event: answer`, `answer` 필드가 같다.
  - `test_chat_stream_emits_error_event_on_failure`: 서비스가 `RuntimeError`면 마지막이 `event: error`이고 `"에이전트 실행 실패"`다.
  - `test_chat_stream_rejects_missing_corp_code_before_streaming`: 400.
  - `test_chat_endpoint_unchanged`: 기존 `/chat` 응답에 흐름 필드가 없다.
- [ ] **Step 2:** 실행한다. 기대: FAIL.
- [ ] **Step 3:** 구현한다.
- [ ] **Step 4:** 전체 테스트를 실행한다. 기대: PASS. `curl -N`으로 실제 서버에 DeepSeek 에이전트 질문을 보내 `event: flow` 줄이 차례로 나오는지 눈으로 확인한다.
- [ ] **Step 5:** 커밋: `feat(api): 흐름 이벤트를 흘리는 채팅 스트리밍 엔드포인트`.

---

### Task 7: 흐름 패널 화면

**Files:**
- Modify: `frontend/src/api.ts` (`streamChat`, `FlowEvent` 타입)
- Create: `frontend/src/flowStore.ts`, `frontend/src/components/FlowPanel.vue`, `frontend/src/flowGraph.ts` (노드·영역·좌표 목록)
- Modify: `frontend/src/components/ChatPanel.vue`, `frontend/src/App.vue`, `frontend/src/style.css`
- Modify: `static/` (빌드 결과)

**Interfaces:**
- Produces:
  - `streamChat(body: ChatRequestBody, onFlow: (e: FlowEvent) => void): Promise<ChatResponse>`. 응답이 2xx가 아니거나 첫 바이트 전에 연결 오류가 나면 `sendChatMessage`로 한 번 다시 보낸다. 스트림이 시작된 뒤 끊기면 `Error("연결이 끊겼습니다. 다시 질문해 주세요")`를 던진다.
  - `flowStore`: `reactive({ events: FlowEvent[], startedAt: number | null, running: boolean })`, `reset()`, `push(e)`.

**동작:**
- 노드·영역은 시안과 같고, 스펙의 표대로 둔다. `ollama_chat`, `claude`, `mcp_ours`, `t_list`를 더한다.
- 노드 상태는 이벤트로 정한다. 같은 `id`의 `start`만 있으면 진행 중(주황 점등), `end`면 완료, `error`면 빨간 테두리다.
- 선은 `from`→`node`를 칠한다. 고정으로 함께 칠하는 선이 있다.
  - `tool_call`의 `from`이 `executor`면 `agentsvc`→`executor`.
  - `from`이 `mcp_ours`면 `claude`→`mcp_ours`.
  - `mcp_call`이 끝나면 `mcp_dart`→`dartapi`, `mcp_krx`→`krx`.
  - Claude 경로의 `dart_*`/`krx_*` 도구가 끝나면 `t_*`→`mcp_*`→외부 API.
- 상태 줄은 진행 중인 가장 최근 단계의 제목과 지난 시간이다. 끝나면 "완료 · 총 N초 · M단계"다.
- 이벤트 기록은 시간순 목록이다. 한 줄을 누르면 `detail` 전체를 펼친다.
- 배치는 `App.vue`의 `layout-grid`를 기업 선택 | 채팅 | 흐름 패널 3열로 바꾼다(넓은 화면). 흐름 패널은 접을 수 있고, 접힘 상태를 `localStorage`의 `flowPanelCollapsed`에 기억한다. 1100px 미만이면 채팅 아래로 내려간다.

- [ ] **Step 1:** 구현하고 `npm run type-check`와 `npm run build`를 실행한다. 기대: 오류 0.
- [ ] **Step 2:** 서버를 다시 띄우고 ego-browser로 확인한다. 화면마다 스크린샷을 남긴다.
  - DeepSeek·기본 "2025년 주당 배당금은?": `chatsvc` → `ollama_embed` → `neo4j` → `deepseek` 순으로 켜지고 답이 온다.
  - DeepSeek·에이전트 "2026년 11월 20일 종가는?": `agentsvc` → `deepseek` → `t_krx` → `mcp_krx` → `krx`가 켜진다.
  - Claude·에이전트 같은 질문: `claude` → `mcp_ours` → `t_krx`가 켜진다.
  - 패널을 접고 새로 고침해도 접힌 채로 남는다.
  - 창 너비 900px에서 패널이 채팅 아래에 온다.
- [ ] **Step 3:** 스트림 엔드포인트를 일시적으로 404로 바꿔(테스트용 서버 설정 없이 브라우저 개발자 도구의 요청 차단으로) 기존 `/chat`으로 답이 오는지 확인한다.
- [ ] **Step 4:** 커밋: `feat(frontend): 채팅 화면의 실시간 요청 흐름 패널`.

---

### Task 8: 문서

- [ ] `docs/architecture.md`에 흐름 패널과 스트리밍 엔드포인트를 더한다. Mermaid가 그려지는지 확인한다.
- [ ] README의 API 표에 `/chat/stream`을, 화면 절에 흐름 패널 설명과 스크린샷을 더한다.
- [ ] `uv run pytest -q -p no:warnings`와 `npm run build`가 통과한다. 커밋: `docs: 실시간 요청 흐름 패널`.
