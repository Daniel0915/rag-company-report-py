# API와 패키지 구조

README에서 옮겨 온 레퍼런스입니다.

## API 엔드포인트

| Method | Path | 설명 |
|---|---|---|
| GET | `/api/company-report/watchlist` | 워치리스트 기업 목록 조회 |
| POST | `/api/company-report/index?bgn_de=&end_de=` | 워치리스트 기업의 공시 색인. 날짜를 모두 생략하면 `update`와 같이 마지막 성공 실행 이후 새 공시(7일 겹침)만 수집하고, `bgn_de`와 `end_de`를 둘 다 주면 그 기간을 backfill처럼 수집. 날짜를 하나만 주거나 형식이 틀리면 422, 이미 수집 중이면 409, DART 일일 한도 초과면 503 |
| POST | `/api/company-report/chat` | `{ question, corpCode, history?, topK?, provider?, agent? }` → 답변 + 근거(공시/뉴스) 목록. `agent: true`면 도구 호출 기록(`toolCalls`)도 포함([에이전트 모드](agent.md)) |
| POST | `/api/company-report/chat/stream` | 본문은 `/chat`과 같음 → `text/event-stream`. 진행 중에 `event: flow`(단계 이벤트: `seq`, `id`, `t_ms`, `phase`, `step`, `node`, `from`, `title`, `detail`, `tool`)를 흘리고, 마지막에 `event: answer`(`/chat`과 같은 응답) 또는 `event: error`. 채팅 화면의 요청 흐름 패널이 씀 |
| POST | `/api/admin/news/fetch` | 워치리스트 전체 기업의 최신 뉴스를 검색·크롤링해 색인 |
| GET | `/api/admin/documents` | 어드민 업로드 문서 목록 |
| POST | `/api/admin/documents` | PDF 업로드 → 텍스트 추출 후 색인 |
| DELETE | `/api/admin/documents/{id}` | 업로드 문서 삭제 |
| GET | `/api/admin/indexed-chunks?corpCode=&sourceType=&limit=&offset=` | 색인된 청크 조회(디버깅/확인용). `sourceType=NEWS`로 뉴스만 필터링 가능 |
| GET | `/api/admin/graph/filers?corpCode=` | 특정 기업에 지분을 공시한 제출인 목록 |
| GET | `/api/admin/graph/related-companies?filerName=` | 특정 제출인이 지분을 공시한 다른 기업 목록 |

경로와 요청/응답 JSON 필드명(camelCase)은 기존 Spring Boot 버전과 동일해서 같은
프론트엔드를 그대로 씁니다. `POST /chat`의 `history`는 프론트엔드(IndexedDB)가
보관하는 최근 대화 몇 턴(`[{role, content}]`)이며, 있으면 백엔드가 후속 질문을
독립형 질문으로 재작성한 뒤 검색합니다. `provider`는 `"local"`(기본값, Ollama),
`"claude"`(로그인된 `claude -p` CLI) 중 하나이고, 그 외 값은 `"local"`로 처리합니다. 응답의
`sources[].docType`이 `"NEWS"`면 해당 출처의 `rceptNo`가 공시 접수번호가 아니라
뉴스 기사 URL입니다.

## 패키지 구조

```
app/
├── main.py                       # FastAPI 엔트리포인트 (라우터 등록 + static/ 서빙)
├── config.py                     # 설정 (.env / 환경변수, Spring의 application.yml 대응)
├── dependencies.py               # 서비스·클라이언트 싱글턴 조립(의존성 주입)
├── models.py                     # 요청/응답 모델 (ChatRequest, ChatResponse, SourceItem 등)
├── watchlist.py                  # 관심 기업 고정 목록 (WATCHLIST)
├── routers/
│   ├── company_report.py         # REST API (watchlist / index / chat)
│   ├── news.py                   # 뉴스 수집 트리거 (POST /api/admin/news/fetch)
│   ├── admin_documents.py        # 어드민 PDF 업로드/조회/삭제
│   ├── chunks.py                 # 색인된 청크 조회(디버깅용)
│   └── graph.py                  # 지분공시 그래프 조회(제출인/관련기업)
├── services/
│   ├── company_report_index.py   # DART 공시 수집 → 청킹 → 기업별 인덱스 색인
│   ├── news_ingest.py            # 뉴스 검색·크롤링 → 청킹 → 기업별 인덱스에 doc_type=NEWS로 합류
│   ├── news_graph.py             # 기사-언론사-기업 그래프 기록 (Company 노드는 공시 그래프와 공유)
│   ├── company_chat.py           # 히스토리 기반 질문 재작성 + Vector Retriever + Text2Cypher 라우팅
│   ├── disclosure_graph.py       # 지분공시 제출인-공시-기업 그래프 기록/조회 + Text2Cypher 실행
│   ├── admin_document.py         # PDF 업로드 → 텍스트 추출 → 색인
│   └── indexed_chunk.py          # 색인된 청크를 있는 그대로 조회(읽기 전용)
├── vector/
│   ├── document.py               # Document (텍스트 + 메타데이터)
│   ├── splitter.py               # tiktoken 기반 토큰 청킹
│   ├── neo4j_store.py            # Neo4j 벡터스토어 (인덱스 생성 / 저장 / 유사도 검색)
│   └── registry.py               # 기업(corp_code)마다 별도 Neo4j 벡터 인덱스/라벨 관리
├── naver/
│   ├── search_scraper.py         # 네이버 뉴스 검색결과 페이지 파싱 → 기사 URL 목록 (API 키 불필요)
│   └── article_scraper.py        # 기사 페이지 본문/제목/언론사/발행일 크롤링
├── llm/
│   ├── ollama.py                 # Ollama 채팅 + 임베딩
│   └── claude_cli.py             # 로그인된 `claude -p` CLI를 서브프로세스로 호출
└── dart/
    ├── client.py                 # DART Open API 클라이언트 (공시검색/원본파일 다운로드)
    ├── xml_reader.py             # 공시 XML → 목차 단위 Document 변환
    ├── dto.py                    # DisclosureItem 등 DART 응답 모델
    └── errors.py                 # DartApiError

tests/                            # pytest 단위 테스트 (DART 클라이언트/XML 파서, 청킹, 채팅 헬퍼 등)
static/                           # 빌드된 프론트엔드 산출물 (원 프로젝트 frontend/ 빌드 결과)
data/                             # 런타임 사이드카 JSON·업로드 파일 (git 미추적)
```

## 운영 참고

- 워치리스트는 [app/watchlist.py](../../app/watchlist.py)의 `WATCHLIST`에 하드코딩(현재:
  삼성전자, F&F, SK하이닉스 등 22개 기업). 기업 추가는 DART `corp_code`를 목록에
  넣으면 됩니다.
- Neo4j 노드 스키마(라벨·`metadata.*` 속성·벡터 인덱스 이름)가 Spring Boot 버전과
  같아서, 기존에 색인해 둔 Neo4j 데이터를 그대로 이어서 씁니다. 벡터 인덱스는
  `bge-m3` 기준 1024차원(`EMBEDDING_DIMENSION`)으로 만들어집니다.
- DART `document.xml` 원본만 지원(`pdf.do`는 API로 안정적으로 못 받아 미지원).
- 대화 히스토리는 브라우저 IndexedDB에 기업별로 저장(서버 미저장) — 브라우저/기기가
  바뀌면 히스토리는 안 보입니다.
- qwen2.5:3b는 소형 모델이라 답변 품질이 완벽하지 않을 수 있어 Claude와
  비교용으로 씁니다. Claude 옵션은 매 질문마다 CLI를 새로 띄워 느리고(수 초~수십 초,
  타임아웃 `CLAUDE_TIMEOUT_SECONDS` 기본 60초), API 과금이 아니라 로그인된 claude.ai
  계정의 사용량을 그대로 씁니다. 모델은 `CLAUDE_MODEL`(기본 `sonnet`)로 바꿀 수 있습니다.
- 뉴스는 네이버 공식 API 대신 검색결과/기사 페이지를 직접 파싱합니다 — 키는 필요
  없지만 페이지 구조가 바뀌면 셀렉터를 다시 손봐야 할 수 있습니다. 기업당 최근
  `NEWS_ARTICLES_PER_COMPANY`(기본 20)건까지만 가져오고, 이미 수집한 URL은
  `data/news-index.json`으로 걸러냅니다. 공시는 `data/company-report-index.json`에
  이미 기록된 접수번호이면 내려받기 전에 건너뜁니다.
- 공시 수집은 이 Python 프로젝트에서만 합니다. 기존 Spring 프로젝트는 같은 Neo4j를
  공유하지만 더 이상 수집을 돌리면 안 됩니다(둘 다 수집하면 청크가 중복됩니다).
- PDF 업로드는 최대 30MB(`MAX_UPLOAD_BYTES`)까지 받습니다.
- `GET /api/admin/indexed-chunks`의 `textPreview`는 본문 앞 200자 미리보기이고,
  실제 채팅 답변에는 전체 청크 텍스트가 쓰입니다.
- 뉴스 스크래핑/그래프 스키마 설계는 참고 프로젝트
  [graphrag-tools-retriever](https://github.com/gongwon-nayeon/graphrag-tools-retriever)에서
  아이디어를 가져왔습니다.
