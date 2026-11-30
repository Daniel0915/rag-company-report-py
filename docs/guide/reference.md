# API와 패키지 구조

## API 엔드포인트

| 메서드 | 경로 | 기능 |
| --- | --- | --- |
| GET | `/api/company-report/watchlist` | 워치리스트 기업 조회 |
| POST | `/api/company-report/index` | 워치리스트 전체 공시 색인 |
| POST | `/api/company-report/chat` | 질문에 답변과 출처 반환 (`provider`에 `deepseek` 지정) |
| POST | `/api/company-report/chat/stream` | 요청 진행과 답변을 SSE로 전달 |
| POST | `/api/admin/news/fetch` | 워치리스트 전체의 최신 뉴스 색인 |
| GET | `/api/admin/documents` | 업로드한 문서 목록 조회 |
| POST | `/api/admin/documents` | PDF에서 텍스트를 추출해 색인 |
| DELETE | `/api/admin/documents/{doc_id}` | 업로드한 문서 삭제 |
| GET | `/api/admin/indexed-chunks` | 색인된 청크 조회 |
| GET | `/api/admin/graph/filers?corpCode=` | 지정한 기업의 지분공시 제출인 조회 |
| GET | `/api/admin/graph/related-companies?filerName=` | 지정한 제출인이 지분을 공시한 다른 기업 조회 |

- 공시 색인은 날짜를 생략하면 `update`와 같은 기간을 조회합니다. 마지막 성공일 7일 전부터 오늘까지이며, 성공 기록이 없으면 최근 2년입니다.
- 공시 기간을 직접 지정할 때는 `bgn_de`와 `end_de`를 모두 `YYYY-MM-DD` 형식으로 보냅니다. 날짜가 잘못되면 HTTP 422, 수집 중이면 409, DART 한도 초과 등으로 수집을 중단하면 503을 반환합니다.
- 청크 조회는 `corpCode`, `sourceType`, `limit`, `offset`을 받습니다. `sourceType=NEWS`는 뉴스만 조회합니다.
- `textPreview`는 청크 본문 앞 200자입니다. 답변에는 청크 본문 전체를 씁니다.

### 채팅 요청과 출처

- 요청에는 `question`과 `corpCode`가 필요합니다. `history`, `topK`, `provider`, `agent`도 보낼 수 있습니다.
- DeepSeek를 쓰려면 `provider: "deepseek"`를 보냅니다. 채팅 화면은 이 값과 `agent: true`를 항상 보냅니다.
- `agent`의 API 기본값은 `false`입니다. 기본 경로의 `topK`는 기본 4개, 최대 20개입니다. 에이전트는 검색 도구 인자로 청크 수를 정합니다.
- 대화 기록은 브라우저의 IndexedDB에만 기업별로 저장합니다. 브라우저가 최근 메시지를 `history`로 보내면 서버는 그 내용을 바탕으로 질문을 다시 씁니다.
- 응답의 `answer`는 답변, `sources`는 출처입니다. `sources[].docType`이 `NEWS`이면 `rceptNo`에 기사 URL이 들어갑니다. 에이전트 응답에는 `toolCalls`도 포함됩니다. [에이전트와 도구](agent.md)

```bash
curl -X POST http://localhost:8080/api/company-report/chat \
  -H 'Content-Type: application/json' \
  -d '{"question": "2025년 주당 배당금은?", "corpCode": "00126380", "provider": "deepseek", "agent": true}'
```

### 스트리밍 응답

```mermaid
sequenceDiagram
    participant UI as 채팅 화면
    participant API as FastAPI

    UI->>API: POST /api/company-report/chat/stream
    API-->>UI: text/event-stream
    loop 요청 처리 중
        API-->>UI: event: flow · 단계 진행
    end
    alt 답변 생성 성공
        API-->>UI: event: answer · ChatResponse
    else 답변 생성 실패
        API-->>UI: event: error · detail
    end
```

- 요청 본문과 최종 답변 형식은 `/api/company-report/chat`과 같습니다. 채팅 화면은 `flow` 이벤트로 요청 흐름 패널을 갱신합니다.
- `flow`에는 `seq`, `id`, `t_ms`, `phase`, `step`, `node`, `from`, `title`, `detail`, `tool`이 들어갑니다.
- 서버 프로세스당 스트림을 최대 8개까지 처리합니다. 한도를 넘는 새 요청에는 HTTP 429를 반환합니다.
- 화면이 연결을 끊으면 서버는 현재 호출을 마친 뒤 다음 처리 단계에 들어가기 전에 멈춥니다.

## 패키지 구조

```text
app/
├── main.py                       # FastAPI 앱과 정적 화면
├── config.py                     # 환경 변수와 기본 설정
├── dependencies.py               # 서비스와 클라이언트 조립
├── models.py                     # API 요청·응답 모델
├── flow.py                       # 요청 흐름 이벤트
├── redaction.py                  # 민감한 값 가림
├── watchlist.py                  # 워치리스트
├── routers/                      # 채팅·수집·관리자 API
├── services/
│   ├── company_chat.py           # 질문 재작성·검색·답변
│   ├── company_report_index.py   # DART 공시 수집·색인
│   ├── disclosure_graph.py       # 공시 관계 저장·조회
│   ├── news_ingest.py            # 뉴스 수집·색인
│   ├── news_graph.py             # 기사·언론사·기업 연결
│   ├── admin_document.py         # PDF 업로드·색인
│   └── indexed_chunk.py          # 색인된 청크 조회
├── agent/
│   ├── service.py                # 에이전트 요청 처리
│   ├── loop.py                   # 모델과 도구 실행 반복
│   ├── tools.py                  # 기본 도구 정의
│   ├── executor.py               # 도구 호출 검사·실행
│   ├── external_mcp.py           # 외부 MCP 도구 연결
│   ├── mcp_pool.py               # 외부 MCP 세션 관리
│   └── mcp_server.py             # 자체 도구를 MCP로 제공
├── guardrails/                   # 질문 검사·자료 정리·답변 검사
├── eval/                         # 문항 생성·평가·비교 CLI
├── ingest/                       # 공시 배치 CLI·장부·상태·알림
├── dart/                         # Open DART API와 공시 XML 파서
├── naver/                        # 네이버 뉴스 검색·기사 파서
├── vector/                       # 청킹과 Neo4j 벡터 인덱스
└── llm/
    ├── openai_compat.py          # DeepSeek API 클라이언트
    ├── ollama.py                 # bge-m3 임베딩
    └── usage.py                  # LLM 호출 사용량 기록

frontend/                         # 채팅·관리자 화면 원본
static/                           # FastAPI가 제공하는 화면 빌드 결과
tests/                            # pytest 테스트
eval/                             # 평가 정답셋과 실행 결과
data/                             # 수집 상태, 색인 장부, 업로드 파일
```

## 운영 참고

| 주제 | 내용 |
| --- | --- |
| 워치리스트 | 현재 22개 기업입니다. 기업 코드는 [`app/watchlist.py`](../../app/watchlist.py)의 `WATCHLIST`에서 관리합니다 |
| Spring Boot 호환 | API 경로와 camelCase 필드, Neo4j 스키마가 호환됩니다. 기존 색인과 프론트엔드를 이어서 쓸 수 있습니다 |
| 중복 수집 | 같은 Neo4j를 공유하면 공시 수집은 Python 프로젝트에서만 실행합니다. 양쪽에서 실행하면 청크가 중복될 수 있습니다 |
| 색인 장부 | 공시는 `data/company-report-index.json`의 접수번호로, 뉴스는 `data/news-index.json`의 기사 URL로 중복을 확인합니다 |
| 공시 원본 | DART `document.xml`을 수집합니다 |
| 뉴스 스크래핑 | 네이버 검색 결과와 기사 페이지를 파싱합니다. 기업당 조회 건수의 기본값은 20이며, 페이지 구조가 바뀌면 파서를 조정해야 할 수 있습니다 |
| 벡터 인덱스 | `bge-m3` 기준 1024차원입니다. 설정 이름은 `EMBEDDING_DIMENSION`입니다 |
| PDF 업로드 | 기본 최대 30MB입니다. 설정 이름은 `MAX_UPLOAD_BYTES`입니다 |

## 참고 자료

- [graphrag-tools-retriever](https://github.com/gongwon-nayeon/graphrag-tools-retriever) · 뉴스 그래프 스키마와 검색 도구를 묶는 구조를 참고했습니다
- [Open DART API 가이드](https://opendart.fss.or.kr/guide/main.do) · 공시 검색, 원문 파일, 재무 조회 API입니다
