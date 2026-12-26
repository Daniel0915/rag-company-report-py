# Live Request Flow Panel on the Chat Screen

[한국어 버전](2026-11-29-live-request-flow-design.md)

2026-11-29 · Status: awaiting user review

## Why

The user wants to see how this project works without reading the code. When a question is sent, the panel shows in real time which component the request is passing through (router, service, LLM, tool, MCP server, DB, external API), on top of the node diagram from `architecture.md`.

What the user decided after looking at the prototype (`static/prototype-flow.html`):

- **Live mode.** Nodes light up while the request is in progress. The user did not choose replay after completion.
- **Node labels.** Use the Korean name with the English name in parentheses, and show the kind (application, tool, MCP server, DB, external API, etc.).
- **Area grouping.** Nodes in the same area are grouped in a dashed box.
- **Placement.** Show it alongside the main chat screen (`http://localhost:8080/`).
- **Approach A.** Move the frontend source (Vue) into this repository and build the panel as a component.

## Goals

- When a question is sent from the main chat screen, the flow panel on the right shows each step of that request the moment it happens.
- Cover both the default path and the agent path, and all three providers (`local`, `deepseek`, `claude`).
- The frontend source lives in this repository's `frontend/`, and `npm run build` produces `static/`. Build output is no longer edited by hand.

## Non-goals

- Replaying a finished request. The event format is designed so it can be used for replay later, but no storage or replay screen is built.
- Storing events. Events flow only to that request's screen and are not kept on the server.
- Changes to the admin screen. It only needs to build as-is after the source move.
- Changes to evaluation (`app/eval`) or to the existing `POST /api/company-report/chat` response.

## What counts as failure (even if it technically works)

- The panel shows a flow that differs from what actually happened. For example, a web search actually ran but the panel shows a disclosure search. Events are emitted only at the actual execution points.
- API keys leak into event details and reach the browser.
- The flow panel slows down chat, or a failure in flow display also makes the answer fail. The answer comes first.
- Features on the current screen are lost during the source move. Examples: the DeepSeek button, the answer-mode toggle, Markdown answers, conversation history, the source list.

## Constraints

- Claude is used only through the subscription CLI (`CLAUDE.md`).
- The frontend source is Vue 3, Vite 5, and TypeScript. Add new dependencies only when truly necessary. A hand-drawn SVG node diagram, as in the prototype, is enough.
- The server is FastAPI. The chat service is synchronous code and runs in a thread.
- On the Claude path, tools run in our MCP server (a separate process) launched by the `claude` CLI. That process's work is currently visible from outside only through a trace file (JSON Lines).

## Options considered

| Option | Description | Assessment |
| --- | --- | --- |
| **A. Move the frontend source into this repository and build Vue components (chosen)** | Copy `~/git/rag-company-report/frontend` to `frontend/`, change the build output to `static/`, and add the flow panel as a component. | **User's choice.** Source and build output live in one place, and the panel can be laid out to fit with the chat. |
| B. Append a standalone script to the built screen | Add one script line to `index.html` that intercepts chat requests and shows the panel. | Fastest, but it runs separately from the chat code and disappears on rebuild. |
| C. Work in the old Java repository and copy only the output | The current approach. | Requires switching between two repositories, and the source and build output have already drifted apart. |

Live delivery method (designer's call):

| Method | Assessment |
| --- | --- |
| **One new streaming endpoint (chosen)** `POST /api/company-report/chat/stream` streams flow events as `text/event-stream` and sends an answer event at the end. | Flow and answer arrive together in one request. No need to pair connections. The existing `/chat` stays unchanged. |
| Existing `/chat` + separate `GET` SSE subscription | The two connections must be paired by request ID, and a late subscription misses earlier events. |
| WebSocket | Bidirectional communication isn't needed. Overkill for this. |

The browser's `EventSource` cannot send POST, so the screen reads the response body with `fetch` and parses the SSE lines itself.

## Design

### Moving the frontend source

1. Copy `~/git/rag-company-report/frontend` (source, config, `package.json`, `package-lock.json`; excluding `node_modules` and `dist`) into this repository's `frontend/`. Git history is not carried over. Record the source commit in the commit message.
2. Change `outDir` in `vite.config.ts` to `../static`. Because `emptyOutDir: true`, files placed by hand in `static/` will be deleted. `static/prototype-flow.html` is a prototype, so deleting it is fine. Any other hand-placed files are moved to `frontend/public/`.
3. Recreate in the source the features that currently exist only in the build output. Two features were hand-edited:
   - Add a DeepSeek button to the answer model selector. The Python server has no `gemini` provider, so the Gemini button is dropped (designer's call).
   - Answer-mode toggle (기본 / 에이전트 (도구 사용) — Default / Agent (uses tools)). Sends `agent: true` in the request.

   Before the move, the builder compares the current screen in `static/assets` against the source to check whether any other features are missing from the source.
   The API shape matches. The current screen in `static/` was built from this source, and the Python server was built to follow the same API as the Java server. Chat and the admin screen currently work as-is on the Python server.
4. Add `frontend/node_modules` to `.gitignore`. Build output (`static/`) is committed as now, because the server must serve it directly.
5. Document the frontend build in the README (`cd frontend && npm ci && npm run build`), and note that the old repository's `frontend/` is no longer the source for this server.

### Screen layout

Wide screens (1100px and up):

```
┌ Company picker ┬──────────────────────────────┬────────────────────────────────────────────────┐
│                │ Chat (~40%)                  │ Request flow (~60%)               [Collapse ▸] │
│                │ Answer model · answer mode   │ Status: running DeepSeek call #2 (2.87s)       │
│                │ Question/answer list         │ Node diagram (dashed areas, live highlighting) │
│                │ Sources                      │ Event log                                      │
│                │ [Question input]             │                                                │
└────────────────┴──────────────────────────────┴────────────────────────────────────────────────┘
```

- The company picker stays where it is now (left). Chat and the flow panel sit side by side to its right. The ratio is the designer's call, and the builder may adjust it while looking at the screen.
- The flow panel is collapsible. The collapsed state is remembered in browser storage (`localStorage`).
- On narrow screens, the flow panel moves below the chat.
- Before a question is sent, the node diagram is shown dimmed with the text "질문을 보내면 요청이 지나가는 곳이 표시됩니다" ("Send a question to see where the request goes").
- Sending a new question clears the previous flow and draws a new one. The previous request's flow stays in its completed state until the next question.

### Nodes and areas (fixed list on the frontend)

The node list and coordinates are hard-coded in the frontend. The server sends only node IDs. The prototype's list is used as-is.

| Area | Node ID · label |
| --- | --- |
| Client | `browser` "채팅 화면 (Browser)" — chat screen |
| Application · FastAPI server process | `router` "API 라우터 (FastAPI /chat)" — API router · `chatsvc` "기본 답변 서비스 (CompanyChatService)" — default answer service · `agentsvc` "에이전트 서비스 (AgentService)" — agent service · `executor` "도구 실행기 (ToolExecutor)" — tool executor · 6 tool nodes |
| Tool nodes | `t_search` "공시 검색" — disclosure search · `t_graph` "지분 그래프 조회" — ownership graph lookup · `t_fin` "재무 조회" — financials lookup · `t_dart` "DART 도구(dart_*)" — DART tools · `t_krx` "주가 조회(krx_*)" — stock price lookup · `t_web` "웹 검색·계산" — web search · calculation |
| LLM · embedding | `ollama_embed` "임베딩 모델 (Ollama bge-m3)" — embedding model · `ollama_chat` "로컬 답변 모델 (Ollama qwen2.5)" — local answer model · `deepseek` "답변 모델 (DeepSeek API)" — answer model · `claude` "답변 모델 (Claude CLI)" — answer model |
| Claude path only | `mcp_ours` "우리 MCP 서버 (mcp_server.py)" — our MCP server. A separate process launched by the Claude CLI |
| External MCP servers · separate processes | `mcp_dart` "전자공시 MCP 서버 (opendart-mcp)" — electronic disclosure MCP server · `mcp_krx` "시세 MCP 서버 (pykrx-mcp)" — market data MCP server |
| DB | `neo4j` "그래프·벡터 DB (Neo4j)" — graph · vector DB |
| External APIs | `dartapi` "전자공시 API (OpenDART)" — electronic disclosure API · `krx` "시세 데이터 (KRX·네이버 금융)" — market data (KRX · Naver Finance) · `tavily` "웹 검색 API (Tavily)" — web search API |

The table mapping tool names to nodes lives on the server (`TOOL_NODES` in `app/flow.py`), because the server needs it to fill the `from` of sub-steps inside a tool (vector search, etc.) with the actual node ID (changed during planning). `dart_*` names map to `t_dart`, `krx_*` to `t_krx`, `web_search` and `calculate` to `t_web`, and `list_recent_disclosures` to `t_list` "최근 공시 목록" (recent disclosures list).

The local answer model and Claude nodes were not in the prototype, so the builder widens the prototype's coordinates and lays them out without overlap. Provider nodes not used by the current request are dimmed.

### Flow events

Shape of one event sent by the server:

```json
{
  "seq": 7,
  "t_ms": 2410,
  "phase": "start",
  "step": "llm_call",
  "node": "deepseek",
  "from": "agentsvc",
  "title": "DeepSeek 호출 #2",
  "detail": {"보낸 것": "대화 + 도구 결과 1개"}
}
```

- `seq`: a number starting from 1 and increasing within the request.
- `t_ms`: milliseconds elapsed since the request started.
- `phase`: one of `start`, `end`, `error`.
  - `start` means the node has started working. The screen lights the node orange and animates the `from`→`node` edge.
  - `end` means it finished. The screen switches the node to the completed state and adds the elapsed time and a result summary to `detail`.
  - `error` marks the failure with a red border.
  - The `start` and `end` of the same step share the same `id`. An `id` field is added to the event. It is separate from `seq`, one per step.
- `step`: step kind. `request`, `route`, `rewrite`, `embed`, `vector_search`, `text2cypher`, `cypher`, `vector_cypher`, `llm_call`, `tool_call`, `mcp_start`, `mcp_call`, `external_call`, `response`.
- `detail`: short key-value pairs to show on screen. Values are strings, each truncated to 300 characters or fewer. Secrets are masked with `redact_secrets`. Full tool results are not included; only the first 200 characters.

At the end of the stream, `event: answer` sends the same JSON as the existing `ChatResponse`. A server error sends `event: error` with a user-facing message. Flow events are `event: flow`.

### Where events are emitted (server)

Events are emitted at the code points where the work actually happens. A per-request collector is held in a `ContextVar`, the same approach as the existing usage recording (`metered()`/`record()` in `app/llm/usage.py`).

- **New module `app/flow.py`.**
  - `recording(sink) -> ContextManager`: turns on the collector for one request.
  - `step(step, node, title, frm=None, detail=None) -> ContextManager`: emits `start`, emits `end` with elapsed time when the block finishes, and emits `error` on exception. A result summary is added inside the block with `s.done(detail)`.
  - When the collector is off (existing `/chat`, evaluation), it does nothing. The cost must be close to zero.
- **Default path (`CompanyChatService`).**
  - `rewrite`: question rewriting when there is conversation history.
  - `embed` → `ollama_embed`, `vector_search` → `neo4j`. Leaves a few retrieved section titles as the result.
  - `text2cypher`: generates Cypher or NONE at the relevant provider node.
  - `cypher` or `vector_cypher` → `neo4j`.
  - `llm_call`: the final answer.
- **Agent path (`AgentService`, `loop.py`, `ToolExecutor`).**
  - `llm_call`: once per model call. The result records the tool names the model chose.
  - `tool_call`: once per tool execution. `from` is `executor`, and the arguments are recorded.
  - Sub-steps are emitted inside tools. `search_disclosures` emits `embed` and `vector_search`, `query_ownership_graph` emits `cypher`, `get_financials` emits an `external_call` to `dartapi`, and `web_search` emits an `external_call` to `tavily`.
- **External MCP (`mcp_pool.py`, `external_mcp.py`).**
  - Emit `mcp_start` when a server is first launched (node `mcp_dart`/`mcp_krx`).
  - Emit `mcp_call` for each `tools/call`.
  - `ExternalMcpPool.call` is invoked on the thread handling the request. Async work runs on the portal thread, but events are emitted inside `call` before and after handing off to the portal, so the collector passed via `copy_context()` is reachable. The pool is created fresh per request (`AgentService.run`), so `mcp_start` appears on the first call within each request.
  - The MCP server's calls to outside APIs are not visible from our code. When `mcp_call` ends, the screen also marks the `mcp_dart`→`dartapi` (or `mcp_krx`→`krx`) edge as completed. This edge is fixed knowledge that "this server uses this API". The frontend code records that fact in a comment.
- **Claude path (`claude_agent.py`, `mcp_server.py`).**
  - The entire CLI run is one `llm_call` step (node `claude`). The number of model calls is not visible from our side.
  - Our MCP server writes `start` and `end` lines to the trace file before and after each tool execution. The `end` line is the same as the record written today; the `start` line is new.
  - While the CLI is running, `run_claude_agent` reads the trace file at a short interval (e.g., 0.2 seconds) and converts new lines into `tool_call` events (via node `mcp_ours`).
  - The existing trace reader (`read_records`) counts only `end` lines as records, so evaluation and the response's `toolCalls` do not change.
  - The trace file is created fresh in a temporary folder for each Claude run (the current structure as-is), so requests don't mix.
  - On screen, nodes light up in the order `claude` → `mcp_ours` → the corresponding tool node (`t_*`) (designer's call). For external MCP tools (`dart_*`, `krx_*`), on `end` the `t_*` → `mcp_*` → external API edges are also marked completed as fixed knowledge. This is the same rule as the external MCP display on the default path.
  - Sub-steps on the Claude path (vector search, launching external MCP servers, etc.) happen inside the MCP server process and are not visible in the first scope. Visibility goes down to the tool level only.
- **LLM clients.** The provider node's `llm_call` is emitted on the service side. No events are added to the clients (`OllamaClient`, `OpenAICompatClient`, `ClaudeCliClient`), because the service knows what a call is for (question rewriting, Text2Cypher, final answer). Token counts can be taken from the existing usage records and added to the `end` result (builder's call).

### Streaming endpoint

`POST /api/company-report/chat/stream`. The request body is the same as the existing `/chat` (`ChatRequest`).

1. On receiving a request, create an event queue. Using `copy_context()`, run the existing `chat_service.chat` or `agent_service.chat` in a thread with `flow.recording(queue.put)` turned on.
2. An async generator pulls events from the queue and sends them as `event: flow` lines.
3. When execution finishes, send `event: answer` and close.
4. On error, send `event: error`. Message rules are the same as the existing `/chat` ("에이전트 실행 실패" ("agent execution failed") for agent failures; the validation message for validation errors).
5. The leading `request` and `route` events are emitted directly by the endpoint. So is the trailing `response`.

Even if the browser disconnects, server-side execution runs to completion (first scope). No mid-run cancellation.

### Frontend components

- Add `streamChat(request, onFlow) -> Promise<ChatResponse>` to `api.ts`. It reads the `fetch` response body and parses SSE lines.
- `ChatPanel.vue` uses `streamChat`. Events are either lifted to the parent (`App.vue`) or accumulated in a small shared state (`flowStore.ts`, `reactive`) (builder's call). If the stream fails before it starts (non-2xx response status, or a connection error before the first byte), retry once with the existing `/chat` so the answer still arrives. If the stream drops after it has started, do not retry (designer's call). The server runs to completion, so resending would spend tokens and Claude subscription usage twice and duplicate conversation history. In that case, show "연결이 끊겼습니다. 다시 질문해 주세요" ("The connection was lost. Please ask again").
- `FlowPanel.vue` is the prototype's live screen ported to Vue.
  - It contains the dashed area boxes, Korean (English) node labels with kind indicators, highlighting of in-progress nodes, edge flow animation, a status line (current step and elapsed time), and an event log list.
  - Clicking a line in the event log expands that step's full `detail`.
- Colors and fonts follow the tokens in the current screen's `style.css`. The prototype's color coding is kept (application blue, tool teal, LLM purple, MCP orange, DB reddish-brown, external API gray, in-progress orange-red).

## Tests

- **`app/flow.py`.** Nothing is emitted when the collector is off. `step` emits `start`/`end` with elapsed time, and `error` on exception. `detail` is truncated to 300 characters and secrets are masked.
- **Event order per path.** Run the default and agent paths with fake providers and fake tools, and check that the node order matches expectations. For example, calling `krx_stock_price` in the agent must produce `llm_call(deepseek)`, `tool_call(t_krx)`, `mcp_call(mcp_krx)`, `llm_call(deepseek)` in that order.
- **Claude trace.** `start`/`end` lines are written, and `read_records` counts only `end`. In-progress reading converts only new lines into events.
- **Endpoint.** Read the stream with `TestClient` and check that `answer` follows the `flow` events. On error, check that an `error` event arrives. The existing `/chat` response is unchanged.
- **Frontend.** `npm run type-check` and `npm run build` pass. Using ego-browser, send a question against the real server and confirm that nodes light up in sequence and the answer arrives. Check DeepSeek with default/agent, and Claude agent, once each.

## Left to the builder

- Node coordinates and panel ratio
- How events are moved into screen state (lifting to the parent or shared state)
- Claude trace read interval
- Whether to attach token counts to `end` results
