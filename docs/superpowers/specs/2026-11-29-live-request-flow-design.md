# 채팅 화면의 실시간 요청 흐름 패널

2026-11-29 · 상태: 사용자 검토 대기

## 왜 하는가

사용자는 코드를 읽지 않고 이 프로젝트가 어떻게 동작하는지 눈으로 보고 싶어 한다. 질문을 보내면 요청이 어느 부품(라우터, 서비스, LLM, 도구, MCP 서버, DB, 외부 API)을 지나고 있는지, `architecture.md`의 노드 그림 위에서 실시간으로 보여 준다.

시안(`static/prototype-flow.html`)을 보고 사용자가 정한 것:

- **실시간 방식.** 진행 중에 노드가 켜진다. 끝난 뒤 재생하는 방식은 고르지 않았다.
- **노드 표기.** 한글 이름과 괄호 안 영어 이름을 쓰고, 종류(애플리케이션, 도구, MCP 서버, DB, 외부 API 등)를 표시한다.
- **영역 표시.** 같은 영역의 노드를 점선 상자로 묶는다.
- **위치.** 메인 채팅 화면(`http://localhost:8080/`)에 함께 띄운다.
- **방법 A.** 화면 원본(Vue)을 이 저장소로 옮겨 와 컴포넌트로 만든다.

## 목표

- 메인 채팅 화면에서 질문을 보내면 오른쪽 흐름 패널에 그 요청의 단계가 일어나는 순간 표시된다.
- 기본 경로와 에이전트 경로, 그리고 세 provider(`local`, `deepseek`, `claude`)를 모두 다룬다.
- 화면 원본이 이 저장소의 `frontend/`에 있고, `npm run build`로 `static/`이 만들어진다. 빌드 파일을 손으로 고치는 일이 없어진다.

## 하지 않는 것

- 끝난 요청을 다시 재생하는 기능. 이벤트 형식은 나중에 재생에 쓸 수 있게 만들되, 저장과 재생 화면은 만들지 않는다.
- 이벤트 저장. 이벤트는 그 요청의 화면에만 흐르고 서버에 남지 않는다.
- 관리자 화면 변경. 원본을 옮기면서 그대로 빌드되기만 하면 된다.
- 평가(`app/eval`)와 기존 `POST /api/company-report/chat` 응답의 변경.

## 실패로 보는 경우 (기술적으로 돌아가도)

- 패널이 실제와 다른 흐름을 보여 준다. 예를 들어 실제로는 웹 검색을 했는데 패널에는 공시 검색으로 보인다. 이벤트는 실제 실행 지점에서만 낸다.
- 이벤트 세부 내용에 API 키가 섞여 브라우저로 간다.
- 흐름 패널 때문에 채팅이 느려지거나, 흐름 표시가 실패하면 답변까지 실패한다. 답변이 먼저다.
- 원본을 옮기면서 지금 화면에 있는 기능이 사라진다. DeepSeek 버튼, 답변 방식 토글, 마크다운 답변, 대화 기록, 출처 목록이 그 예다.

## 제약

- Claude는 구독 CLI로만 쓴다(`CLAUDE.md`).
- 화면 원본은 Vue 3, Vite 5, TypeScript다. 새 의존성은 꼭 필요할 때만 넣는다. 노드 그림은 시안처럼 직접 그린 SVG로 충분하다.
- 서버는 FastAPI다. 채팅 서비스는 동기 코드라 스레드에서 돈다.
- Claude 경로의 도구는 `claude` CLI가 띄운 우리 MCP 서버(별도 프로세스)에서 실행된다. 그 프로세스의 일은 지금도 트레이스 파일(JSON Lines)로만 밖에 알려진다.

## 고려한 방법

| 방법 | 내용 | 판단 |
| --- | --- | --- |
| **A. 화면 원본을 이 저장소로 옮겨 Vue 컴포넌트로 (선택)** | `~/git/rag-company-report/frontend`를 `frontend/`로 복사하고, 빌드 위치를 `static/`으로 바꾸고, 흐름 패널을 컴포넌트로 붙인다. | **사용자 선택.** 원본과 결과물이 한곳에 모이고, 채팅과 어울리게 배치할 수 있다. |
| B. 빌드된 화면에 독립 스크립트를 덧붙임 | `index.html`에 스크립트 한 줄을 넣어 채팅 요청을 가로채 패널을 띄운다. | 가장 빠르지만 채팅 코드와 따로 놀고, 다시 빌드하면 사라진다. |
| C. 예전 자바 저장소에서 작업하고 결과만 복사 | 지금 방식. | 저장소 두 개를 오가야 하고, 이미 원본과 빌드 파일이 어긋나 있다. |

실시간 전달 방식(설계자 판단):

| 방식 | 판단 |
| --- | --- |
| **새 스트리밍 엔드포인트 하나 (선택)** `POST /api/company-report/chat/stream`이 `text/event-stream`으로 흐름 이벤트를 흘리고, 마지막에 답변 이벤트를 보낸다. | 요청 하나로 흐름과 답이 함께 온다. 연결을 짝지을 필요가 없다. 기존 `/chat`은 그대로 둔다. |
| 기존 `/chat` + 별도 `GET` SSE 구독 | 요청 ID로 두 연결을 짝지어야 하고, 구독이 늦으면 앞쪽 이벤트를 놓친다. |
| WebSocket | 양방향이 필요 없다. 이 정도에는 과하다. |

브라우저의 `EventSource`는 POST를 못 하므로, 화면은 `fetch`로 응답 본문을 읽으며 SSE 줄을 직접 해석한다.

## 설계

### 화면 원본 옮기기

1. `~/git/rag-company-report/frontend`(소스, 설정, `package.json`, `package-lock.json`. `node_modules`와 `dist` 제외)를 이 저장소의 `frontend/`로 복사한다. git 이력은 옮기지 않는다. 출처 커밋은 커밋 메시지에 적는다.
2. `vite.config.ts`의 `outDir`를 `../static`으로 바꾼다. `emptyOutDir: true`이므로 `static/`에 손으로 둔 파일이 지워진다. `static/prototype-flow.html`은 시안이라 지워져도 된다. 그 밖에 손으로 둔 파일이 있으면 `frontend/public/`으로 옮긴다.
3. 지금 빌드 파일에만 있는 기능을 원본에 다시 만든다. 손으로 고친 기능은 둘이다.
   - 답변 모델에 DeepSeek 버튼 추가. Python 서버에는 `gemini` provider가 없으므로 Gemini 버튼은 뺀다(설계자 판단).
   - 답변 방식 토글(기본 / 에이전트 (도구 사용)). 요청에 `agent: true`를 싣는다.

   빌더는 옮기기 전에 지금 `static/assets`의 화면과 원본을 비교해, 이 밖에 원본에 없는 기능이 있는지 확인한다.
   API 모양은 맞는다. 지금 `static/`의 화면은 이 원본으로 빌드한 것이고, Python 서버는 자바 서버와 같은 API를 따르도록 만들어졌다. 지금 Python 서버에서 채팅과 관리자 화면이 그대로 동작하고 있다.
4. `.gitignore`에 `frontend/node_modules`를 넣는다. 빌드 결과(`static/`)는 지금처럼 커밋한다. 서버가 그대로 서빙해야 하기 때문이다.
5. README에 화면 빌드 방법(`cd frontend && npm ci && npm run build`)을 적고, 예전 저장소의 `frontend/`는 더 이상 이 서버의 원본이 아니라고 적는다.

### 화면 배치

넓은 화면(1100px 이상):

```
┌ 기업 선택 ┬──────────────────────┬──────────────────────────────────────┐
│          │ 채팅 (약 40%)          │ 요청 흐름 (약 60%)        [접기 ▸]    │
│          │ 답변 모델 · 답변 방식   │ 상태: 진행 중 DeepSeek 호출 #2 (2.87초)│
│          │ 질문/답변 목록         │ 노드 그림 (영역 점선, 실시간 점등)       │
│          │ 출처                   │ 이벤트 기록                            │
│          │ [질문 입력]            │                                      │
└──────────┴──────────────────────┴──────────────────────────────────────┘
```

- 기업 선택은 지금 자리(왼쪽)에 그대로 둔다. 채팅과 흐름 패널을 그 오른쪽에 나란히 놓는다. 비율은 설계자 판단이며 빌더가 화면을 보며 조정해도 된다.
- 흐름 패널은 접을 수 있다. 접힘 상태는 브라우저 저장소(`localStorage`)에 기억한다.
- 좁은 화면에서는 흐름 패널이 채팅 아래로 내려간다.
- 질문을 보내기 전에는 노드 그림을 흐리게 보여 주고 "질문을 보내면 요청이 지나가는 곳이 표시됩니다"라고 적는다.
- 새 질문을 보내면 이전 흐름을 지우고 새로 그린다. 직전 요청의 흐름은 다음 질문 전까지 완료 상태로 남는다.

### 노드와 영역 (화면 쪽 고정 목록)

노드 목록과 좌표는 화면 코드에 고정한다. 서버는 노드 ID만 보낸다. 시안의 목록을 그대로 쓴다.

| 영역 | 노드 ID · 표기 |
| --- | --- |
| 클라이언트 | `browser` 채팅 화면 (Browser) |
| 애플리케이션 · FastAPI 서버 프로세스 | `router` API 라우터 (FastAPI /chat) · `chatsvc` 기본 답변 서비스 (CompanyChatService) · `agentsvc` 에이전트 서비스 (AgentService) · `executor` 도구 실행기 (ToolExecutor) · 도구 노드 6개 |
| 도구 노드 | `t_search` 공시 검색 · `t_graph` 지분 그래프 조회 · `t_fin` 재무 조회 · `t_dart` DART 도구(dart_*) · `t_krx` 주가 조회(krx_*) · `t_web` 웹 검색·계산 |
| LLM · 임베딩 | `ollama_embed` 임베딩 모델 (Ollama bge-m3) · `ollama_chat` 로컬 답변 모델 (Ollama qwen2.5) · `deepseek` 답변 모델 (DeepSeek API) · `claude` 답변 모델 (Claude CLI) |
| Claude 경로 전용 | `mcp_ours` 우리 MCP 서버 (mcp_server.py). Claude CLI가 띄우는 별도 프로세스 |
| 외부 MCP 서버 · 별도 프로세스 | `mcp_dart` 전자공시 MCP 서버 (opendart-mcp) · `mcp_krx` 시세 MCP 서버 (pykrx-mcp) |
| DB | `neo4j` 그래프·벡터 DB (Neo4j) |
| 외부 API | `dartapi` 전자공시 API (OpenDART) · `krx` 시세 데이터 (KRX·네이버 금융) · `tavily` 웹 검색 API (Tavily) |

도구 이름에서 노드로 가는 표는 서버(`app/flow.py`의 `TOOL_NODES`)에 둔다. 도구 안에서 일어나는 하위 단계(벡터 검색 등)의 `from`을 실제 노드 ID로 채우려면 서버가 알아야 하기 때문이다(계획 단계에서 바꿈). `dart_*` 이름은 `t_dart`로, `krx_*`는 `t_krx`로, `web_search`와 `calculate`는 `t_web`으로, `list_recent_disclosures`는 `t_list` 최근 공시 목록으로 간다.

로컬 답변 모델과 Claude 노드가 시안에 없던 것이므로, 빌더는 시안의 좌표를 넓혀 겹치지 않게 배치한다. 지금 요청이 쓰지 않는 provider 노드는 흐리게 둔다.

### 흐름 이벤트

서버가 보내는 이벤트 하나의 모양:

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

- `seq`: 요청 안에서 1부터 늘어나는 번호.
- `t_ms`: 요청 시작부터 지난 밀리초.
- `phase`: `start`, `end`, `error` 중 하나.
  - `start`는 그 노드가 일하기 시작했다는 뜻이다. 화면은 노드를 주황으로 켜고 `from`→`node` 선을 움직인다.
  - `end`는 끝났다는 뜻이다. 화면은 노드를 완료 상태로 바꾸고, `detail`에 걸린 시간과 결과 요약을 더해 보여 준다.
  - `error`는 실패를 빨간 테두리로 표시한다.
  - 같은 단계의 `start`와 `end`는 같은 `id`를 가진다. 이벤트에 `id` 필드를 더한다. `seq`와 별개로 단계마다 하나씩이다.
- `step`: 단계 종류. `request`, `route`, `rewrite`, `embed`, `vector_search`, `text2cypher`, `cypher`, `vector_cypher`, `llm_call`, `tool_call`, `mcp_start`, `mcp_call`, `external_call`, `response`.
- `detail`: 화면에 보여 줄 짧은 키-값. 값은 문자열이고, 하나당 300자 이하로 자른다. 비밀값은 `redact_secrets`로 가린다. 도구 결과 전문은 넣지 않고 앞 200자만 넣는다.

스트림의 마지막에는 `event: answer`로 기존 `ChatResponse`와 같은 JSON을 보낸다. 서버 오류는 `event: error`와 사용자에게 보여 줄 문장을 보낸다. 흐름 이벤트는 `event: flow`다.

### 이벤트를 내는 곳 (서버)

이벤트는 실제로 그 일이 일어나는 코드 지점에서 낸다. 요청마다 이벤트를 모으는 수집기를 `ContextVar`로 둔다. 기존 사용량 기록(`app/llm/usage.py`의 `metered()`/`record()`)과 같은 방식이다.

- **새 모듈 `app/flow.py`.**
  - `recording(sink) -> ContextManager`: 요청 하나 동안 수집기를 켠다.
  - `step(step, node, title, frm=None, detail=None) -> ContextManager`: `start`를 내고, 블록이 끝나면 걸린 시간과 함께 `end`를 내고, 예외가 나면 `error`를 낸다. 결과 요약은 블록 안에서 `s.done(detail)`로 더한다.
  - 수집기가 꺼져 있으면(기존 `/chat`, 평가) 아무 일도 하지 않는다. 비용이 거의 없어야 한다.
- **기본 경로 (`CompanyChatService`).**
  - `rewrite`: 대화 기록이 있을 때 질문 다시 쓰기.
  - `embed` → `ollama_embed`, `vector_search` → `neo4j`. 검색된 섹션 제목 몇 개를 결과로 남긴다.
  - `text2cypher`: 해당 provider 노드에서 Cypher를 만들거나 NONE.
  - `cypher` 또는 `vector_cypher` → `neo4j`.
  - `llm_call`: 최종 답변.
- **에이전트 경로 (`AgentService`, `loop.py`, `ToolExecutor`).**
  - `llm_call`: 모델 호출마다 한 번. 결과에 모델이 고른 도구 이름을 남긴다.
  - `tool_call`: 도구 실행마다 한 번. `from`은 `executor`이고, 인자를 남긴다.
  - 도구 안에서 하위 단계를 낸다. `search_disclosures`는 `embed`와 `vector_search`, `query_ownership_graph`는 `cypher`, `get_financials`는 `dartapi`로 가는 `external_call`, `web_search`는 `tavily`로 가는 `external_call`이다.
- **외부 MCP (`mcp_pool.py`, `external_mcp.py`).**
  - 서버를 처음 띄울 때 `mcp_start`를 낸다(노드 `mcp_dart`/`mcp_krx`).
  - `tools/call`마다 `mcp_call`을 낸다.
  - `ExternalMcpPool.call`은 요청을 처리하는 스레드에서 불린다. 비동기 처리는 포털 스레드에서 돌지만, 이벤트는 `call` 안에서 포털에 넘기기 전후에 낸다. 그래서 `copy_context()`로 넘긴 수집기가 닿는다. 풀은 요청마다 새로 만든다(`AgentService.run`). 따라서 `mcp_start`는 그 요청에서 처음 부를 때마다 보인다.
  - MCP 서버가 바깥 API에 가는 것은 우리 코드에서 보이지 않는다. `mcp_call`이 끝나면 화면이 `mcp_dart`→`dartapi`(또는 `mcp_krx`→`krx`) 선을 함께 완료로 칠한다. 이 선은 "그 서버가 그 API를 쓴다"는 고정 지식이다. 화면 코드에 그 사실을 주석으로 적는다.
- **Claude 경로 (`claude_agent.py`, `mcp_server.py`).**
  - CLI 실행 전체가 `llm_call`(노드 `claude`) 한 단계다. 모델 호출 횟수는 우리 쪽에서 보이지 않는다.
  - 우리 MCP 서버는 도구 실행 전후로 트레이스 파일에 `start`와 `end` 줄을 쓴다. `end` 줄은 지금 쓰는 기록과 같고, `start` 줄이 새로 생긴다.
  - `run_claude_agent`는 CLI가 도는 동안 트레이스 파일을 짧은 간격(예: 0.2초)으로 읽어, 새 줄을 `tool_call` 이벤트(노드 `mcp_ours` 경유)로 바꿔 낸다.
  - 기존 트레이스 읽기(`read_records`)는 `end` 줄만 기록으로 센다. 그래야 평가와 응답의 `toolCalls`가 바뀌지 않는다.
  - 트레이스 파일은 Claude 실행마다 임시 폴더에 새로 만든다(지금 구조 그대로). 요청끼리 섞이지 않는다.
  - 화면에서는 `claude` → `mcp_ours` → 해당 도구 노드(`t_*`) 순으로 켠다(설계자 판단). 외부 MCP 도구(`dart_*`, `krx_*`)는 `end` 때 `t_*` → `mcp_*` → 외부 API 선을 고정 지식으로 함께 완료 처리한다. 기본 경로의 외부 MCP 표시와 같은 규칙이다.
  - Claude 경로의 하위 단계(벡터 검색, 외부 MCP 서버 띄우기 등)는 MCP 서버 프로세스 안에서 일어나 1차 범위에서 보이지 않는다. 도구 단위까지만 보인다.
- **LLM 클라이언트.** provider 노드의 `llm_call`은 서비스 쪽에서 낸다. 클라이언트(`OllamaClient`, `OpenAICompatClient`, `ClaudeCliClient`)에는 이벤트를 넣지 않는다. 한 호출이 무엇을 위한 것인지(질문 다시 쓰기, Text2Cypher, 최종 답변)는 서비스가 알기 때문이다. 토큰 수는 기존 사용량 기록에서 가져와 `end`의 결과에 더할 수 있다(빌더 판단).

### 스트리밍 엔드포인트

`POST /api/company-report/chat/stream`. 요청 본문은 기존 `/chat`과 같다(`ChatRequest`).

1. 요청을 받으면 이벤트 큐를 만든다. `copy_context()`로 `flow.recording(queue.put)`을 켠 채 스레드에서 기존 `chat_service.chat` 또는 `agent_service.chat`을 실행한다.
2. 비동기 생성기가 큐에서 이벤트를 꺼내 `event: flow` 줄로 보낸다.
3. 실행이 끝나면 `event: answer`를 보내고 닫는다.
4. 오류가 나면 `event: error`를 보낸다. 문구 규칙은 기존 `/chat`과 같다(에이전트 실패는 "에이전트 실행 실패", 검증 오류는 그 문구).
5. 맨 앞 `request`와 `route` 이벤트는 엔드포인트가 직접 낸다. 맨 끝 `response`도 같다.

브라우저가 연결을 끊어도 서버 쪽 실행은 끝까지 간다(1차 범위). 중간 취소는 하지 않는다.

### 화면 컴포넌트

- `api.ts`에 `streamChat(request, onFlow) -> Promise<ChatResponse>`를 둔다. `fetch`의 응답 본문을 읽으며 SSE 줄을 해석한다.
- `ChatPanel.vue`는 `streamChat`을 쓴다. 이벤트는 부모(`App.vue`)로 올리거나 작은 공유 상태(`flowStore.ts`, `reactive`)에 쌓는다(빌더 판단). 스트림이 시작되기 전에 실패하면(응답 상태가 2xx가 아니거나, 첫 바이트 전에 연결 오류) 기존 `/chat`으로 한 번 다시 시도해 답변은 받게 한다. 스트림이 시작된 뒤 끊기면 다시 시도하지 않는다(설계자 판단). 서버는 끝까지 실행하므로, 다시 보내면 토큰과 Claude 구독 사용량을 두 번 쓰고 대화 기록이 겹친다. 이때는 "연결이 끊겼습니다. 다시 질문해 주세요"를 보여 준다.
- `FlowPanel.vue`가 시안의 실시간 화면을 Vue로 옮긴 것이다.
  - 영역 점선 상자, 한글(영어) 노드와 종류 표시, 진행 중 노드 점등, 선 흐름 효과, 상태 줄(진행 중 단계와 지난 시간), 이벤트 기록 목록을 담는다.
  - 이벤트 기록의 한 줄을 누르면 그 단계의 `detail` 전체를 펼친다.
- 색과 글꼴은 지금 화면의 `style.css` 토큰을 따른다. 시안의 색 구분(애플리케이션 파랑, 도구 청록, LLM 보라, MCP 주황, DB 적갈색, 외부 API 회색, 진행 중 주황빨강)은 유지한다.

## 테스트

- **`app/flow.py`.** 수집기가 꺼져 있으면 아무것도 내지 않는다. `step`이 `start`/`end`와 걸린 시간을 내고, 예외에서 `error`를 낸다. `detail`이 300자로 잘리고 비밀값이 가려진다.
- **경로별 이벤트 순서.** 가짜 provider와 가짜 도구로 기본 경로와 에이전트 경로를 돌려, 노드 순서가 기대와 같은지 확인한다. 예를 들어 에이전트에서 `krx_stock_price`를 부르면 `llm_call(deepseek)`, `tool_call(t_krx)`, `mcp_call(mcp_krx)`, `llm_call(deepseek)` 순이어야 한다.
- **Claude 트레이스.** `start`/`end` 줄이 생기고, `read_records`는 `end`만 센다. 진행 중 읽기가 새 줄만 이벤트로 바꾼다.
- **엔드포인트.** `TestClient`로 스트림을 읽어 `flow` 이벤트들 뒤에 `answer`가 오는지 확인한다. 오류 때는 `error` 이벤트가 오는지 확인한다. 기존 `/chat` 응답은 그대로다.
- **화면.** `npm run type-check`와 `npm run build`가 통과한다. ego-browser로 실제 서버에서 질문을 보내, 노드가 차례로 켜지고 답변이 오는지 확인한다. DeepSeek와 기본/에이전트, 그리고 Claude 에이전트를 한 번씩 본다.

## 빌더에게 맡기는 것

- 노드 좌표와 패널 비율
- 이벤트를 화면 상태로 옮기는 방식(부모로 올리기 또는 공유 상태)
- Claude 트레이스를 읽는 간격
- `end` 결과에 토큰 수를 붙일지 여부
