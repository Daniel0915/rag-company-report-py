# 에이전트, Tool Calling, MCP

DeepSeek 에이전트는 질문에 필요한 도구를 골라 실행하고, 그 결과를 근거로 답합니다. 채팅 화면은 항상 이 방식으로 답변을 생성합니다.

## 질문 처리 흐름

```mermaid
flowchart TD
    q["질문"] --> gin{"Guardrails<br/>질문 검사"}
    gin -->|"차단"| block["안내 문구 반환"]
    gin -->|"통과"| llm["DeepSeek 호출<br/>도구 정의 최대 13개 전달"]
    llm --> pick{"도구 호출이 필요한가?"}
    pick -->|"예"| check{"실행기 검사<br/>인자 · 반복 · 한도"}
    check -->|"통과"| run["도구 실행"]
    check -->|"거절"| err["오류 결과"]
    run --> clean["Guardrails<br/>결과 속 지시문 제거"]
    clean --> llm
    err --> llm
    pick -->|"아니오"| ans["최종 답변"]
    ans --> gout["Guardrails<br/>답변 검사"]
    gout --> out["답변·출처·도구 호출 기록 표시"]
```

- 계산이 필요하면 `calculate`를 호출합니다.
- 기본 도구는 [`app/agent/tools.py`](../../app/agent/tools.py), 외부 MCP 도구는 [`app/agent/external_mcp.py`](../../app/agent/external_mcp.py)에 정의합니다.
- [`app/agent/loop.py`](../../app/agent/loop.py)는 모델 호출을 반복하고, [`app/agent/executor.py`](../../app/agent/executor.py)는 도구를 실행합니다.

## 도구 13개

| 도구 | 데이터 출처 | 기능 | 필요한 설정·서비스 |
| --- | --- | --- | --- |
| `search_disclosures` | Neo4j 벡터 인덱스 | 공시·뉴스 청크 검색. `doc_type=NEWS`는 뉴스만 검색 | Ollama `bge-m3` |
| `get_financials` | DART API | 주요 계정(매출, 영업이익, 순이익) | `DART_API_KEY` |
| `list_recent_disclosures` | Neo4j 그래프 | 최근 공시 목록 (기간·유형·개수) | - |
| `query_ownership_graph` | Neo4j 그래프 | 읽기 전용 Cypher (최대 200행, 10초) | - |
| `calculate` | - | 사칙연산과 괄호 | - |
| `web_search` | Tavily | 공시에 없는 정보 | `TAVILY_API_KEY` |
| `dart_largest_shareholder` | 외부 MCP · `opendart-mcp` | 최대주주·특수관계인 지분 | `DART_API_KEY` |
| `dart_dividend` | 외부 MCP · `opendart-mcp` | 주당 배당금, 배당성향, 배당수익률 | `DART_API_KEY` |
| `dart_executives` | 외부 MCP · `opendart-mcp` | 임원 현황 | `DART_API_KEY` |
| `dart_financial_index` | 외부 MCP · `opendart-mcp` | 수익성·안정성·성장성·활동성 지표 | `DART_API_KEY` |
| `krx_stock_price` | 외부 MCP · `pykrx-mcp` | 일별 시가·고가·저가·종가·거래량 (최대 31일) | - |
| `krx_market_cap` | 외부 MCP · `pykrx-mcp` | 일별 시가총액·상장주식 수 (최대 31일) | `KRX_ID`, `KRX_PW` |
| `krx_market_fundamentals` | 외부 MCP · `pykrx-mcp` | 일별 PER·PBR·EPS·BPS (최대 31일) | `KRX_ID`, `KRX_PW` |

기업이 워치리스트에 없거나, 결과가 비어 있거나, 외부 API 오류가 나면 `ok=false`를 반환합니다. 모델은 다른 도구를 쓰거나 이미 확보한 근거로 답할 수 있습니다.

## 도구 호출 검사

```mermaid
flowchart LR
    call["도구 호출"] --> s{"인자가 스키마에 맞는가?"}
    s -->|"아니요"| e1["인자 오류 반환"]
    s -->|"예"| r{"같은 도구와 인자로<br/>이미 호출했는가?"}
    r -->|"예"| e2["반복 호출 거절"]
    r -->|"아니요"| l{"질문당 6회 한도에 도달했는가?"}
    l -->|"예"| e3["호출 거절<br/>지금까지의 근거로 답변 요청"]
    l -->|"아니요"| ok["실행"]
```

실행기는 호출을 거절한 이유도 모델에 돌려줍니다. 모델은 그 이유를 보고 다음 행동을 정합니다.

## 외부 MCP 도구

앱의 **MCP 클라이언트**는 외부 MCP 서버에서 필요한 도구만 골라 에이전트에 연결합니다.

```mermaid
sequenceDiagram
    participant E as 도구 실행기
    participant P as MCP 클라이언트<br/>(mcp_pool.py)
    participant S as opendart-mcp<br/>(uvx로 띄움)
    participant D as OpenDART API

    E->>P: dart_dividend(year=2025)
    Note over P: 회사 코드 추가<br/>보고서 코드 변환
    alt 현재 질문에서 이 서버를 처음 호출
        P->>S: 서버 시작 (uvx, 약 0.3~0.6초)
    end
    P->>S: tools/call get_dividend_info
    S->>D: 배당 조회
    D-->>S: 결과
    S-->>P: JSON
    Note over P: status로 오류 확인<br/>결과를 표로 요약하고 키 가림
    P-->>E: 결과와 출처 (DART_API, 접수번호)
```

| 규칙 | 내용 |
| --- | --- |
| 연결 범위 | `opendart-mcp`는 83개 중 4개, `pykrx-mcp`는 3개를 연결합니다. 전체 도구 설명은 4만 자가 넘습니다 |
| 기업 범위 | 실행기가 채팅에서 선택한 기업의 회사 코드와 종목 코드를 채웁니다 |
| 실행 환경 | 외부 서버는 MCP SDK 1.x를 씁니다. `uvx --with "mcp<2"`로 별도 환경에서 시작합니다 |
| 실행 기간 | 서버를 처음 호출할 때 시작하고 질문 처리가 끝나면 닫습니다 |
| 실패 처리 | 서버 시작에 실패하거나 30초 안에 응답이 없으면 해당 호출이 실패합니다. 에이전트는 답변을 이어갑니다 |
| 인증 정보 | DART 키는 `opendart-mcp`에, KRX 계정은 `pykrx-mcp`에 전달합니다. 비밀값이 담긴 서버 `stderr`는 로그에서 제외합니다 |
| 결과 크기 | 행 목록을 `columns`와 `rows`로 구성한 표로 바꿔 4,000자 안에 담습니다 |

첫 실행에서 패키지를 내려받느라 30초를 넘길 수 있습니다. 아래 명령으로 미리 받아 둘 수 있습니다.

```bash
uvx --with "mcp<2" opendart-mcp@0.1.0 --help
uvx --with "mcp<2" pykrx-mcp@0.1.3 --help
```

다른 MCP 클라이언트는 이 프로젝트의 MCP 서버에서 자체 도구를 쓸 수 있습니다. [`app/agent/mcp_server.py`](../../app/agent/mcp_server.py)

## 요청과 응답

DeepSeek 에이전트의 호출 예시는 [채팅 요청과 출처](reference.md#채팅-요청과-출처)에 있습니다.

| 응답 필드 | 내용 |
| --- | --- |
| `answer` | 최종 답변. 끝에 Guardrails 안내가 붙을 수 있습니다 |
| `sources` | 출처. `docType`이 `DART_API`·`KRX`·`WEB`이면 외부 도구 결과입니다 |
| `toolCalls` | 호출 순서대로 `name`, `arguments`, `ok`, `summary`(결과 앞 200자) |

| 상황 | 응답 |
| --- | --- |
| `corpCode`가 비어 있음 | HTTP 400 |
| 에이전트 실행 실패 (모델 오류, 시간 초과) | HTTP 502, `"에이전트 실행 실패"` |
| `history`가 있음 | 후속 질문을 독립된 질문으로 다시 쓴 뒤 에이전트에 넘깁니다 |
| 검색 개수 | 모델이 검색 도구의 인자로 정합니다 |

요청의 진행 단계는 `/chat/stream`에서 받을 수 있습니다. [스트리밍 응답](reference.md#스트리밍-응답)

## 설정 (`.env`)

| 이름 | 기본값 | 용도 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | - | DeepSeek 공식 API 키 (선불 크레딧) |
| `DEEPSEEK_MODEL` | `deepseek-flash` | 모델 이름 |
| `AGENT_MAX_TOOL_CALLS` | `6` | 질문당 도구 호출 한도 |
| `AGENT_EXTERNAL_MCP` | `true` | 외부 MCP 도구 사용 여부 |
| `AGENT_EXTERNAL_MCP_TIMEOUT_SECONDS` | `30` | 외부 서버 시작·호출 시간 제한 |
| `TAVILY_API_KEY` | - | `web_search`에 필요합니다. 비어 있으면 해당 호출이 실패합니다 |
| `KRX_ID`, `KRX_PW` | - | 시가총액·투자지표 도구를 쓰려면 둘 다 필요합니다 |

DeepSeek 공식 API는 응답에 비용을 포함하지 않습니다. 실제 사용액은 DeepSeek 콘솔에서 확인합니다.

## 에이전트 평가

평가에서는 `--agent`로 에이전트를 켜고, `--external-mcp`로 외부 MCP 도구를 추가합니다. [평가 실행과 비교](evaluation.md#평가-실행과-비교)

| 에이전트 평가 지표 | 뜻 |
| --- | --- |
| `tool_selection` | 기대한 도구를 하나 이상 호출한 비율 |
| `unnecessary_web` | 기대 도구 목록에 없는 웹 검색을 호출한 비율 |
| `tool_errors` | 문항당 실패한 도구 호출 수 |
| `tool_calls` | 문항당 도구 호출 수 |

- 검색 지표(`hit_*`)는 `search_disclosures`가 반환한 청크로 계산합니다.
- 답변을 채점할 때는 모든 도구 결과를 근거로 씁니다.
- 지표 전체는 [답변 평가](evaluation.md)에 있습니다.

## 참고 자료

- [Model Context Protocol 명세](https://modelcontextprotocol.io/specification/latest) · MCP 클라이언트와 서버 구현의 기준입니다
- [opendart-mcp](https://pypi.org/project/opendart-mcp/) · [pykrx-mcp](https://pypi.org/project/pykrx-mcp/) · 붙여 쓴 외부 MCP 서버입니다
- [DeepSeek API 문서: Tool Calls](https://api-docs.deepseek.com/guides/tool_calls) · 도구 정의와 호출 형식의 기준입니다
- [uv: 도구 실행(uvx)](https://docs.astral.sh/uv/concepts/tools/) · 외부 MCP 서버를 이 저장소와 분리해 띄우는 방식입니다
- [Open DART API 가이드](https://opendart.fss.or.kr/guide/main.do) · 공시 검색, 원문 파일, 재무 조회 API입니다
- [pykrx](https://github.com/sharebook-kr/pykrx) · pykrx-mcp가 감싸는 KRX 시세 라이브러리입니다
- [Tavily 문서](https://docs.tavily.com/) · `web_search` 도구가 쓰는 검색 API입니다
