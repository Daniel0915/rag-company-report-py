# RAG: 검색과 그래프

README에서 옮겨 온 RAG 설명입니다. 공시·뉴스를 어떻게 저장하고, 질문에 맞는 근거를 어떻게 찾는지 다룹니다.

## 아키텍처

```mermaid
flowchart LR
    FE["프론트엔드\n채팅 · 관리자 페이지"]
    BE["FastAPI 백엔드\n색인 · 검색 · 채팅"]
    NEO4J[("Neo4j\n벡터 인덱스 + 그래프")]
    LLM[("LLM\nOllama · Claude")]
    SRC[("DART 공시 · 네이버 뉴스")]

    FE <-- "질문 / 답변" --> BE
    BE -- "① 공시·뉴스 수집" --> SRC
    BE <-- "② 청크 저장 · 검색\n(Vector + Text2Cypher)" --> NEO4J
    BE <-- "③ 임베딩 · 답변 생성" --> LLM
```

- **① 공시·뉴스 수집**: DART 공시(XML)는 목차 단위로 분해, 뉴스는 네이버 검색결과·
  기사 페이지를 파싱(API 키 불필요)해서 본문을 가져옵니다. 둘 다 청킹 후 같은 기업
  전용 Neo4j 인덱스에 저장되고(뉴스는 `doc_type=NEWS`로 구분), 지분공시 제출인/뉴스
  기사-언론사 관계는 그래프로도 함께 기록됩니다. 변경 없는 공시·이미 수집한 기사
  URL은 재수집하지 않습니다.
- **② 검색**: 질문을 임베딩해 기업 전용 인덱스에서 유사도 검색(Vector Retriever,
  뉴스 키워드면 `doc_type=NEWS`로 필터). 집계·랭킹처럼 벡터 검색만으로 안 되는
  그래프 질문이면 LLM이 즉석에서 Cypher를 생성해 실행(Text2Cypher), 실패하면 고정
  조회로 폴백합니다.
- **③ 답변**: 대화 히스토리가 있으면 먼저 후속 질문을 독립형으로 재작성한 뒤, 위
  검색 결과를 근거로 로컬(Ollama)/Claude 중 선택한 모델이 답변을 생성합니다.

## 그래프 DB 스키마

지분공시 제출인 관계와 뉴스 기사 관계를 하나의 Neo4j 그래프로 구성합니다(참고:
[graphrag-tools-retriever](https://github.com/gongwon-nayeon/graphrag-tools-retriever)의 뉴스 그래프 스키마 구조를 참고해
`Company` 노드를 공시 그래프와 뉴스 그래프가 공유하도록 확장했습니다).

```mermaid
graph LR
    Filer(("Filer 제출인\nname")) -- "DISCLOSED\n공시했다" --> Report(("Report 공시\nrcept_no, report_nm,\nrcept_dt, pblntf_ty"))
    Report -- "FILED_BY\n제출 대상 기업" --> Company(("Company 기업\ncorp_code, name,\nstock_code"))
    Media(("Media 언론사\nname")) -- "PUBLISHED\n보도했다" --> Article(("Article 기사\nurl, title,\npublished_date"))
    Article -- "ABOUT\n관련 기업" --> Company
    Article -- "HAS_CHUNK\n본문 청크" --> Chunk[["CompanyReportChunk_{corpCode}\n벡터 청크 (doc_type=NEWS)"]]
```

- **Company (기업)**: 워치리스트 기업 (`corp_code`가 유일키) — 지분공시 그래프와 뉴스
  그래프가 공유하는 중심 노드
- **Report (공시)**: DART 공시 1건 (`rcept_no`가 유일키), `Company`에 `FILED_BY`(제출
  대상 기업)로 연결
- **Filer (제출인)**: 지분공시 제출인, `Report`에 `DISCLOSED`(공시했다)로 연결
  (대량보유상황보고서/임원·주요주주소유보고서에서만 생성)
- **Article (기사)**: 뉴스 기사 1건 (`url`이 유일키), `Company`에 `ABOUT`(관련 기업)으로
  연결, 실제 본문이 담긴 벡터 청크 노드에 `HAS_CHUNK`(본문 청크)로 연결
- **Media (언론사)**: 언론사, `Article`에 `PUBLISHED`(보도했다)로 연결

이 스키마는 Text2Cypher 라우터 프롬프트에 그대로 포함되어 LLM이 보고 Cypher를 생성합니다.

## 그래프 생성 과정

그래프는 답변 시점이 아니라 **공시·뉴스를 색인할 때** Neo4j에 기록합니다. 관계의
원천은 DART 목록과 수집한 뉴스의 메타데이터입니다. 공시·기사 본문 전체에서 LLM으로
개체와 관계를 추출해 지식 그래프를 만드는 방식은 아닙니다.

1. **공시** — [`company_report_index.py`](../../app/services/company_report_index.py)의
   `CompanyReportIndexService._index_disclosure()`가 DART 목록의 공시마다
   [`disclosure_graph.py`](../../app/services/disclosure_graph.py)의 `DisclosureGraphService.record_disclosure()`를
   호출합니다. `corp_code`로 `Company`, `rcept_no`로 `Report`를 `MERGE`하고
   `Report-[:FILED_BY]->Company`를 연결합니다. 지분공시(`pblntf_ty=D`)는 목록의
   `flr_nm`(제출인)이 비어 있지 않고 대상 기업명과 다를 때 `Filer`를 만들고
   `Filer-[:DISCLOSED]->Report`를 연결합니다. 공시 XML 본문은 별도로 섹션 분리·청킹해
   기업별 벡터 인덱스에 저장하며, 공시 청크와 `Report` 사이에 직접 관계를 만들지는
   않습니다. 검색 시 청크의 `rcept_no` 메타데이터로 해당 `Report`를 찾습니다.
2. **뉴스** — [`news_ingest.py`](../../app/services/news_ingest.py)의
   `NewsIngestService._ingest_article()`가 기사 본문을 청킹해 기업별 벡터 인덱스에 저장한 뒤,
   [`news_graph.py`](../../app/services/news_graph.py)의 `NewsGraphService.record_article()`을
   호출합니다. 기사 URL로 `Article`, 검색 대상 기업의 `corp_code`로 `Company`를
   `MERGE`해 `Article-[:ABOUT]->Company`로 연결합니다. 언론사 정보가 있으면
   `Media-[:PUBLISHED]->Article`을 만들고, 저장된 뉴스 청크 ID로
   `Article-[:HAS_CHUNK]->청크`를 연결합니다. 본문에서 언급된 다른 기업을 자동
   추출해 `ABOUT` 관계를 추가하지는 않습니다.

## 검색 전략: Vector Retriever + Text2Cypher

[graphrag-tools-retriever](https://github.com/gongwon-nayeon/graphrag-tools-retriever)의
`ToolsRetriever`(검색 방식을 통합하는 구조)에서 아이디어를 가져왔습니다. 매 질문마다
벡터 검색을 수행하고, 그래프 조회는 Text2Cypher를 시도한 뒤 필요하면 검색된 청크에
연결된 관계를 고정 Cypher로 확장합니다.

1. **Vector Retriever** — 질문을 임베딩해 기업 전용 인덱스에서 유사도 상위 topK개
   청크 조회. "뉴스/기사" 키워드가 있으면 `doc_type='NEWS'` 필터를 추가로 걸되, Neo4j
   필터가 ANN 검색 이후 적용되는 post-filter라 후보군을 넉넉히(200개) 가져온 뒤 잘라
   씁니다(안 그러면 후보에 뉴스가 하나도 안 걸려 0건이 될 수 있음).
2. **Text2Cypher** — 집계·랭킹처럼 벡터 검색만으로 안 되는 그래프 질문이면 LLM이
   스키마를 보고 Cypher를 생성해 읽기 전용으로 실행. 쓰기 구문은 정규식으로 차단하고,
   쿼리를 생성하지 않거나 실행 실패·결과 없음이면 검색된 지분공시 청크의 `rcept_no`와
   뉴스 청크의 `article_url`을 기준으로 고정 Cypher 관계 확장
   (`expand_retrieved_context`)을 수행합니다. 해당 청크가 없으면 그래프 확장을 건너뜁니다.
