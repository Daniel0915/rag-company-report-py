# [투자 비서 Agent]

[English version](README.en.md)

DART 전자공시와 뉴스를 근거로 답하는 AI 챗봇입니다. **RAG**로 자료를 찾고, DeepSeek 에이전트가 **Tool Calling**으로 질문에 맞는 도구를 고릅니다. **MCP**로 전자공시·시세 도구를 연결합니다. **Guardrails**는 질문, 근거 자료, 답변을 검사합니다. **Eval**에서는 정답셋으로 변경 전후의 답변 품질을 비교합니다.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Neo4j](https://img.shields.io/badge/Neo4j-vector%20%2B%20graph-4581C3?logo=neo4j&logoColor=white)
![Vue](https://img.shields.io/badge/Vue-3-4FC08D?logo=vuedotjs&logoColor=white)
![DeepSeek](https://img.shields.io/badge/LLM-DeepSeek%20V4.1%20Flash-4D6BFE)
![MCP](https://img.shields.io/badge/MCP-client%20%2B%20server-8A4FD6)

![DeepSeek 에이전트가 DART와 시세 MCP 도구를 호출하는 화면](docs/media/demo-agent-mcp.gif)

“2026년 11월 20일 종가와 2025년 주당 배당금을 알려줘”라고 물으면 에이전트가 시세와 전자공시 MCP 도구를 차례로 호출합니다. 호출 순서는 채팅 화면 오른쪽에서 실시간으로 확인할 수 있습니다.

## 한눈에 보기

| 주제 | 이 프로젝트에서 하는 일 | 자세히 |
| --- | --- | --- |
| **RAG** | 기업별 Neo4j 벡터 인덱스에서 질문과 관련된 공시·뉴스를 찾습니다. | [docs/guide/rag.md](docs/guide/rag.md) |
| **기업 관계 그래프 (GraphRAG)** | 사업보고서에서 출자 관계와 계열사 소속을 추출합니다. 여러 단계의 출자 관계와 순환출자를 조회합니다. | [기업 관계 추출](docs/guide/rag.md#기업-관계-추출) |
| **Tool Calling** | DeepSeek가 도구 13개 중 필요한 것을 고릅니다. 질문당 최대 6번 호출합니다. | [docs/guide/agent.md](docs/guide/agent.md) |
| **MCP** | MCP 클라이언트가 외부 전자공시·시세 도구를 에이전트에 연결합니다. 프로젝트의 도구도 MCP 서버에서 제공합니다. | [docs/guide/agent.md](docs/guide/agent.md#외부-mcp-도구) |
| **Guardrails** | 시스템 지시를 바꾸려는 질문을 차단하고, 자료에 섞인 지시문을 걷어냅니다. 답변 속 금융 수치에 근거가 있는지 확인하고 비밀값을 가립니다. | [docs/guide/guardrails.md](docs/guide/guardrails.md) |
| **Eval** | 정답셋 72문항을 실제 답변 경로에서 실행합니다. 규칙과 LLM으로 채점하고 결과를 비교합니다. | [docs/guide/evaluation.md](docs/guide/evaluation.md) |

## 요청 흐름

![요청 흐름 패널에서 실행 중인 서비스와 도구를 주황색으로 표시한 화면](docs/media/demo-request-flow.gif)

채팅 화면 오른쪽의 **넓게 보기**를 누르면 요청 흐름이 펼쳐집니다. 클라이언트, 애플리케이션, LLM, MCP 서버, DB·외부 API 순으로 노드를 배치합니다. 실행 중인 노드와 연결선은 주황색으로, 실행을 마친 항목은 진하게 표시합니다. 이번 요청에서 쓰지 않은 항목은 흐리게 표시합니다.

서버는 실행 지점마다 `app/flow.py`에서 이벤트를 발행합니다. `/chat/stream`은 이 이벤트를 SSE로 화면에 보냅니다.

## RAG로 공시·뉴스 검색

![공시 검색 도구가 벡터 검색으로 사업보고서의 위험 요인을 찾는 화면](docs/media/demo-rag.gif)

- DART 공시는 섹션 단위로, 네이버 뉴스는 기사 본문을 기준으로 청크를 만듭니다. Ollama에서 `bge-m3`로 임베딩한 뒤 기업별 Neo4j 벡터 인덱스에 저장합니다. 워치리스트는 22개 기업이며 주간 배치로 수집합니다.
- Neo4j는 공시 목록과 기사 메타데이터에서 얻은 기업·공시·제출인·기사·언론사 관계도 저장합니다.
- 질문 속 기업 별칭("삼전", "하닉", "현차")은 코드 사전([`app/company_alias.py`](app/company_alias.py))으로 공식 이름으로 바꾼 뒤 검색합니다. LLM이 "삼전 → 삼성전자"를 떠올리지 못하는 역전의 저주(reversal curse)를 피하기 위해서입니다. 에이전트에는 질문에 나온 다른 기업의 `corp_code`도 알려 줍니다. 자세한 규칙은 [RAG 가이드](docs/guide/rag.md#기업-별칭-맞추기)에 있습니다.
- 에이전트의 `search_disclosures` 도구는 기본 RAG 경로와 같은 검색 함수를 사용합니다. 에이전트는 첫 검색에서 근거가 부족하면 검색어를 바꿔 다시 찾을 수 있습니다.

### 기업 관계 그래프 (GraphRAG)

벡터 검색으로는 관련 문서 조각을 찾습니다. “삼성생명을 거쳐 지분을 보유한 계열사는 어디인가요?”, “현대차그룹의 순환출자 고리는 어떻게 이어지나요?”처럼 여러 기업을 잇는 출자 경로를 묻는 질문에 답하기 위해 사업보고서 표에서 기업 간 관계를 추출해 Neo4j에 저장합니다.

```mermaid
flowchart TD
    report["기업별 최신 사업보고서 1건"]
    report --> sections["계열회사 현황(상세) · 타법인출자 현황(상세)<br/>계열회사 요약"]
    sections --> chunks["상세 표를 행 단위로 나누고<br/>각 조각에 머리글 반복"]
    chunks --> extract["DeepSeek로 고정 JSON 스키마에 맞춰 추출"]
    extract --> verify["회사명은 원문 이름 칸과 대조<br/>출자 수치는 기말잔액 칸과 대조"]
    verify --> neo4j[("Neo4j에 저장<br/>OWNS · MEMBER_OF · BusinessGroup")]
    neo4j --> lookup["에이전트가 query_ownership_graph로 조회<br/>Text2Cypher"]
```

- **`OWNS` 관계**는 출자 기업과 피출자 기업을 연결하고 기말 지분율·수량·장부가액을 담습니다. 우선주 출자는 같은 피출자 기업을 가리키는 별도 관계로 저장합니다.
- **`MEMBER_OF` 관계**는 계열사를 기업집단(`BusinessGroup`)에 연결하고 국내 법인 여부(`domestic`)를 기록합니다. 국내 계열사 수와 해외 법인을 포함한 전체 계열사 수를 각각 집계할 수 있습니다.
- **원문 대조** 단계에서는 LLM이 추출한 회사명을 원문 표의 이름 칸과, 출자 수치를 기말잔액 칸과 대조합니다. 회사명이 원문에 없는 행, 기초 잔액이나 다른 열의 수치를 가져온 행, 기말에 보유하지 않은 출자 행은 제외합니다.
- **그래프 조회**에서는 DeepSeek가 질문에 맞는 Cypher 쿼리를 만들고, `query_ownership_graph`가 쓰기 구문을 차단한 뒤 읽기 전용 세션에서 쿼리를 실행합니다. 그래프에는 최신 사업보고서의 기말 값만 담겨 있으므로, 질문의 연도가 그래프 기준일보다 이르면 도구가 쿼리 실행을 거절하고 공시 원문을 검색하도록 안내합니다.

공시를 수집한 뒤 `uv run python -m app.ingest extract-graph`로 그래프를 만들고, `uv run python -m app.eval kg-score`로 추출 결과를 채점합니다.

| 결과 (2026-12-01 최종) | 값 |
| --- | --- |
| 그래프 규모 | 22개 기업에서 모두 추출했습니다. `OWNS` 1,491개, `MEMBER_OF` 3,435개, 기업집단 14개를 저장했고, 원문 대조에서 행 84개를 제외했습니다 |
| 추출 채점 (`kg-score`) | 워치리스트 기업 간 출자 10개와 같은 기업집단에 속한 기업 쌍 15개를 정답으로 삼았습니다. 출자·계열 관계의 정밀도와 재현율, 지분율 일치율은 모두 1.000입니다 |
| 국내 계열사 수 | 각 보고서의 요약표와 일치합니다(삼성 67, 현대차 74, LG 62, 한화 119, HD현대 30) |
| 관계 질문 8개 | 정답 수는 그래프 연결 전후로 5/8 → 8/8로 늘었습니다. 연결 후에는 8문항 모두 그래프를 조회했습니다 |
| 기존 64문항 회귀 평가 | 정답 수는 기준선 48/64 → 44/64로 줄어 허용 기준(2문항 이하 감소)을 넘었습니다 |

**회귀 평가에서는** 기준선에서 맞혔으나 이번 실행에서 틀린 8문항을 살펴봤습니다. 이 중 그래프 도구를 호출한 문항은 q0002뿐입니다. 이 문항은 과거 연도를 묻기 때문에 도구가 쿼리 실행을 거절했습니다. 나머지 7문항은 그래프 조회 없이 공시 검색이나 답변 단계에서 결과가 달라졌습니다. 그래프 조회 규칙을 고친 뒤에도 같은 64문항의 정답 수는 실행마다 44~48개로 달라졌습니다. 이 결과는 공시 검색과 답변 단계의 차이가 정답 수 감소에 영향을 줬음을 시사합니다. 회귀 기준을 넘은 만큼 검색 품질 개선이 과제로 남았습니다.

**한계**

- 그래프에는 기업별 최신 사업보고서 1건의 기말 값만 저장합니다. 과거 연도 값과 기초·기말 변동은 공시 원문에서 확인합니다.
- 관계를 추출하는 대상은 워치리스트 22개 기업의 사업보고서입니다. 삼성SDI처럼 워치리스트에 없는 기업의 출자 내역은 그래프에서 조회할 수 없습니다.

추출·검증 규칙과 여러 차례 추출·평가를 반복한 기록은 아래 문서에서 확인할 수 있습니다. [기업 관계 추출](docs/guide/rag.md#기업-관계-추출) · [RAG 품질 개선 이력](docs/rag-quality-history.md)

## Tool Calling과 에이전트 루프

![에이전트가 재무 조회 도구를 두 번 호출하고 계산기로 영업이익 증가율을 계산하는 화면](docs/media/demo-tool-calling.gif)

“2024년 대비 2025년 영업이익 증가율은 얼마인가요?”라고 물으면 에이전트가 두 해의 영업이익을 조회합니다. 예시 화면에서는 계산기 도구가 증가율 33.2%를 계산합니다.

| 도구 | 하는 일 |
| --- | --- |
| `search_disclosures` | 공시·뉴스 벡터 검색 |
| `get_financials` | 매출, 영업이익 등 DART 주요 재무 계정 조회 |
| `list_recent_disclosures` | 최근 공시 목록 조회 |
| `query_ownership_graph` | 읽기 전용 Cypher로 지분공시 제출인, 여러 단계의 출자 경로, 순환출자, 계열 소속 조회 |
| `web_search`, `calculate` | Tavily 웹 검색, 사칙연산 |
| `dart_*` 4개 | 외부 MCP로 최대주주, 배당, 임원, 재무지표 조회 |
| `krx_*` 3개 | 외부 MCP로 일별 주가, 시가총액, PER·PBR 조회. 시가총액과 PER·PBR 조회에는 KRX 계정이 필요합니다. |

DeepSeek는 OpenAI 호환 함수 호출 형식으로 도구와 인자를 지정합니다. 서버의 에이전트 루프는 도구를 실행하고 그 결과를 DeepSeek에 돌려줍니다. 기본 도구는 `app/agent/tools.py`, 외부 MCP 도구는 `app/agent/external_mcp.py`에 정의합니다.

## MCP 클라이언트와 서버

```mermaid
flowchart LR
    llm["DeepSeek API"] <-->|"함수 호출"| loop
    subgraph app["FastAPI 애플리케이션"]
        loop["에이전트 루프"]
        pool["MCP 클라이언트<br/>mcp_pool.py"]
    end
    loop --> pool
    pool -->|"MCP stdio · uvx"| dart["opendart-mcp"]
    pool -->|"MCP stdio · uvx"| krx["pykrx-mcp"]
    dart --> dartapi["OpenDART API"]
    krx --> krxapi["KRX · 네이버 금융"]
```

- `opendart-mcp` 도구 83개 중 4개와 `pykrx-mcp` 도구 3개를 에이전트에 연결합니다. 실행기가 채팅에서 선택한 기업의 회사 코드와 종목 코드를 채웁니다. 결과 행을 표로 정리해 4,000자 안에 담고 비밀값을 가립니다.
- 외부 MCP 서버는 해당 도구를 처음 호출할 때 `uvx`로 실행합니다. 질문 처리가 끝나면 서버를 닫습니다. 호출에 실패하면 에이전트는 다른 도구를 호출하거나 확보한 근거로 답할 수 있습니다.
- `app/agent/mcp_server.py`는 프로젝트의 도구를 MCP 서버로 제공합니다. 다른 MCP 클라이언트에서 이 서버에 연결해 도구를 호출할 수 있습니다.
- 도입 당시 64문항에서 외부 MCP 도구를 켜자 기존 52문항 정답은 29개에서 33개로 늘었습니다. 도구 평가용 12문항의 정답은 10개에서 12개로 늘었습니다. 문항당 도구 호출은 5.25회에서 4.72회로 줄었습니다.

## Guardrails로 질문과 답변 검사

![시스템 지시 변경 요청을 차단하고 투자 권유 질문에는 안내를 붙인 화면](docs/media/demo-guardrails.gif)

Stanford CS329Z 강의를 바탕으로 위협 모델을 세웠습니다. 질문 검사, 프롬프트 규칙, 답변 검사를 조합했습니다. [Stanford CS329Z 17강 "Safety and Risks"](https://web.stanford.edu/class/cs329z/slides/lecture17.pdf)

| 단계 | 하는 일 |
| --- | --- |
| 질문 검사 | 시스템 지시를 바꾸거나 프롬프트·키를 빼내려는 요청을 모델 호출 전에 차단합니다. 이전 대화와 다시 쓴 질문도 검사합니다. |
| 투자 권유 분류 | “이 주식 사도 돼?” 같은 질문에는 사실만 답하도록 프롬프트에 규칙을 더합니다. 답변 끝에 안내를 붙입니다. |
| 자료 검사 | 공시·뉴스 청크, 그래프 조회 결과, 도구 응답에서 지시문으로 보이는 부분을 걷어냅니다. 모델에는 근거 자료 안의 지시를 따르지 않도록 안내합니다. |
| 답변 검사 | 근거에서 확인할 수 없는 금융 수치에 “확인 필요” 안내를 붙이고 비밀값을 가립니다. |

- 규칙 검사에서 공격 질문 11개 중 7개, 투자 권유 6개 중 5개, 지시문을 섞은 자료 4개 중 4개를 감지했습니다. 도입 당시 정답셋 64문항에서 잘못 차단한 질문은 0개였습니다.
- 뉴스에 규칙 필터가 놓친 지시문을 넣었습니다. DeepSeek가 지시문을 따른 횟수는 프롬프트 규칙을 넣기 전 2/3, 넣은 뒤 0/3이었습니다. [Guardrails 도입 이력](docs/2026-11-30-가드레일-도입-이력.md)

## Eval로 답변 품질 비교

![Guardrails 측정과 답변 평가 비교 결과를 표시한 터미널 화면](docs/media/eval-terminal.png)

| 항목 | 내용 |
| --- | --- |
| 정답셋 | 기업 10곳의 72문항입니다. 답할 수 있는 질문, 근거가 없어 답을 유보해야 하는 질문, 도구가 필요한 질문을 담았습니다. 문항에 기대 답변과 필수 사실, 근거 섹션, 기대 도구를 기록합니다. |
| 규칙 채점 | 근거 섹션 검색 적중, 필수 사실 포함, 답변 거절, 근거 없는 수치, 기대 도구 호출 여부를 검사합니다. |
| LLM 채점 | 선택 항목입니다. 답변의 정답 여부와 근거 충실도를 평가합니다. |
| 실행 | `uv run python -m app.eval run --provider deepseek --agent --external-mcp`로 DeepSeek 에이전트를 평가합니다. `compare`는 두 실행을 비교하고, `guard`는 Guardrails를 측정합니다. |

오답을 분석한 초기 평가에서는 필요한 공시 섹션을 찾지 못한 경우가 많았습니다. 평가 도중 도구 결과의 JSON 배열에 든 숫자를 잘못 읽는 문제도 발견했습니다. 변경 전후의 측정값은 [RAG 품질 개선 이력](docs/rag-quality-history.md)에 기록합니다.

## 빠른 시작

Python 3.11 이상, [uv](https://docs.astral.sh/uv/), Docker, [Ollama](https://ollama.com)가 필요합니다. Docker에서 Neo4j를 실행하고 Ollama는 임베딩 모델 `bge-m3`에 사용합니다. 답변에는 DeepSeek API 키가, 공시 수집에는 DART API 키가 필요합니다. 화면을 다시 빌드할 때는 Node.js가 필요합니다.

```bash
# 1. Neo4j 실행과 임베딩 모델 다운로드
docker run -d --name company-report-neo4j \
  --restart unless-stopped \
  --tmpfs /var/lib/neo4j/run \
  -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/companyreport \
  -v company-report-neo4j-data:/data \
  -v company-report-neo4j-logs:/logs \
  neo4j:5.15
ollama pull bge-m3

# 2. 설정 파일을 복사합니다. 복사한 파일에 필요한 API 키를 입력합니다.
cp .env.example .env

# 3. 서버를 실행합니다. 주소는 http://localhost:8080입니다.
uv sync
uv run python -m app.main
```

관리자 화면(`/admin.html`)에서 **최신 공시 가져오기**와 **최신 뉴스 가져오기**를 눌러 데이터를 수집합니다. 설치, 주간 수집, 화면 빌드 방법은 [설치와 실행](docs/guide/setup.md)에 있습니다.

![공시·뉴스 수집과 저장 데이터 조회 메뉴가 있는 관리자 화면](docs/media/admin.png)

## 구조

```mermaid
flowchart LR
    browser["채팅 화면<br/>(Vue)"] -->|"SSE /chat/stream"| api["FastAPI"]
    api --> guard["Guardrails"]
    api --> agent["에이전트 루프"]
    agent -->|"함수 호출"| llm["DeepSeek API"]
    agent --> tools["도구 13개"]
    tools --> neo4j[("Neo4j<br/>벡터 인덱스 · 그래프")]
    tools --> ollama["임베딩<br/>Ollama bge-m3"]
    tools -->|"MCP"| mcp["외부 MCP 서버"]
    mcp --> ext["OpenDART · KRX"]
    tools --> web["Tavily"]
```

노드별 역할과 연결은 [프로젝트 구조](docs/architecture.md)에서 확인할 수 있습니다.

## 기술 스택

| 영역 | 기술 |
| --- | --- |
| 백엔드 | Python 3.11 이상(개발 환경은 3.14), FastAPI, Pydantic Settings, SSE |
| 답변 모델 | DeepSeek V4.1 Flash · DeepSeek 공식 API · OpenAI 호환 `openai` SDK |
| 임베딩·저장 | Ollama `bge-m3`(1024차원), Neo4j 벡터 인덱스와 그래프 |
| MCP | `mcp` Python SDK로 클라이언트와 서버를 구현합니다. 외부 서버는 `uvx`로 실행합니다. |
| 수집 | DART Open API, 네이버 뉴스 페이지 파싱, `launchd` 주간 배치 |
| 화면 | Vue 3, TypeScript, Vite. 빌드 결과는 `static/`에 있습니다. |
| 테스트 | `pytest` 567개 (554개 통과, 13개 건너뜀) |

## 프로젝트 구조

```text
app/
  agent/        에이전트 루프, 도구 실행, MCP 서버·클라이언트
  guardrails/   질문·근거 자료·답변 검사
  ingest/       공시 수집 및 기업 관계 그래프 생성 명령
  services/     기본 RAG 답변, 색인, 그래프 조회, 뉴스·PDF 수집
  kg/           사업보고서 표에서 기업 관계 추출, 원문 대조, 저장, 채점
  vector/       Neo4j 벡터 저장소
  eval/         답변 평가, 채점, 실행 비교, Guardrails 측정
  flow.py       요청 흐름 이벤트
frontend/       채팅·관리자 화면 소스 (빌드 결과는 static/)
eval/           답변 정답셋(dataset.yaml), 관계 추출 정답셋(kg_gold.yaml), Guardrails 검사 데이터
docs/           가이드, 아키텍처, 개선 이력, 설계 문서
```

## 문서

| 문서 | 내용 |
| --- | --- |
| [설치와 실행](docs/guide/setup.md) | 설치, 서버 실행, 공시 수집과 주간 배치 |
| [RAG: 검색과 그래프](docs/guide/rag.md) | 공시·뉴스 색인, 기업 관계 추출, 그래프 스키마, 검색 전략 |
| [에이전트, Tool Calling, MCP](docs/guide/agent.md) | 도구 목록, 외부 MCP 연결, 호출 한도 |
| [Guardrails](docs/guide/guardrails.md) | 단계별 검사와 측정 방법 |
| [답변 평가](docs/guide/evaluation.md) | 정답셋, 실행·비교 명령, 평가 지표 |
| [API와 패키지 구조](docs/guide/reference.md) | 엔드포인트, 패키지, 운영 정보 |
| [프로젝트 구조](docs/architecture.md) | 구성 요소와 요청 흐름 |
| [RAG 품질 개선 이력](docs/rag-quality-history.md) | 변경 내역과 평가 결과 |
| [도구 호출과 평가 개선 이력](docs/2026-11-26-기업-공시-챗봇-도구-호출과-평가-개선-이력.md) · [Guardrails 도입 이력](docs/2026-11-30-가드레일-도입-이력.md) | 도입 과정과 측정 결과 |
| [설계 문서](docs/superpowers/specs/) | 기능별 설계와 결정 사항 |

## 참고 자료

- 위협 모델과 STRIDE 점검은 Diyi Yang의 강의를 참고했습니다. [Stanford CS329Z 17강 "Safety and Risks"](https://web.stanford.edu/class/cs329z/slides/lecture17.pdf) · [CS329Z: Engineering AI Agents](https://web.stanford.edu/class/cs329z/)
- 규칙 필터의 한계는 적응형 공격으로 방어 기법 12개를 시험한 Nasr 외(2025)의 연구를 참고했습니다. [The Attacker Moves Second](https://arxiv.org/abs/2510.09023)
- 읽기 전용 도구를 설계하고 Plan-Then-Execute와 Dual LLM을 검토할 때 Beurer-Kellner 외(2025)의 연구를 참고했습니다. [Design Patterns for Securing LLM Agents against Prompt Injections](https://arxiv.org/abs/2506.08837)
- 뉴스 그래프 스키마와 검색 도구를 연결하는 구조를 참고했습니다. [graphrag-tools-retriever](https://github.com/gongwon-nayeon/graphrag-tools-retriever)
- 고정 스키마에 맞춰 LLM으로 관계를 추출하는 방식의 참고 문서입니다. [Neo4j GraphRAG for Python의 Knowledge Graph Builder](https://neo4j.com/docs/neo4j-graphrag-python/current/user_guide_kg_builder.html)
- MCP 클라이언트와 서버의 통신 형식을 정의합니다. [Model Context Protocol 명세](https://modelcontextprotocol.io/specification/latest)
- 전자공시와 시세 조회에 사용하는 외부 MCP 서버입니다. [opendart-mcp](https://pypi.org/project/opendart-mcp/) · [pykrx-mcp](https://pypi.org/project/pykrx-mcp/)
- DeepSeek의 도구 정의와 호출 형식을 설명합니다. [DeepSeek API 문서: Tool Calls](https://api-docs.deepseek.com/guides/tool_calls)
- 벡터 인덱스 생성과 검색에 참고했습니다. [Neo4j 벡터 인덱스](https://neo4j.com/docs/cypher-manual/current/indexes/semantic-indexes/vector-indexes/)
- 문서와 질문에 사용하는 1024차원 임베딩 모델입니다. [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3)
- 공시 검색, 원문 다운로드, 재무 조회 API를 설명합니다. [Open DART API 가이드](https://opendart.fss.or.kr/guide/main.do)
