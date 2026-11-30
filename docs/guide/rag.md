# RAG 검색과 그래프

공시·뉴스를 색인하고, 벡터 검색과 그래프 조회로 질문의 근거를 찾습니다.

## 공시·뉴스·PDF 저장

```mermaid
flowchart LR
    dart["DART 공시<br/>document.xml"] --> split1["목차에 따라 섹션으로 나누기"]
    news["네이버 뉴스<br/>검색 결과·기사 페이지"] --> split2["기사 본문을 청크로 나누기"]
    pdf["관리자 화면에서 PDF 업로드"] --> split3["텍스트 추출 후 청크로 나누기"]
    split1 --> emb["Ollama bge-m3로 임베딩<br/>1024차원"]
    split2 --> emb
    split3 --> emb
    emb --> vec[("기업별 Neo4j<br/>벡터 인덱스")]
    dart -->|"공시 목록 메타데이터"| g[("Neo4j 그래프<br/>Company · Report · Filer")]
    news -->|"기사 메타데이터"| g2[("Neo4j 그래프<br/>Article · Media")]
```

| 항목 | 내용 |
| --- | --- |
| 기업 | 색인 대상은 워치리스트의 22개 기업입니다. [`app/watchlist.py`](../../app/watchlist.py) |
| 인덱스 | 기업마다 `company-report-index-{corp_code}`를 씁니다. 뉴스는 `doc_type=NEWS`로 구분합니다 |
| 중복 방지 | 이미 처리한 공시 접수번호와 기사 URL은 건너뜁니다 |
| 그래프 생성 | 색인할 때 DART 공시 목록과 기사 메타데이터만으로 관계를 만듭니다 |

## 그래프 스키마

```mermaid
flowchart LR
    Filer(("Filer<br/>제출인")) -->|"DISCLOSED<br/>공시 제출"| Report(("Report<br/>공시"))
    Report -->|"FILED_BY<br/>제출 대상"| Company(("Company<br/>기업"))
    Media(("Media<br/>언론사")) -->|"PUBLISHED<br/>기사 발행"| Article(("Article<br/>기사"))
    Article -->|"ABOUT<br/>관련 기업"| Company
    Article -->|"HAS_CHUNK"| Chunk[["뉴스 청크<br/>벡터"]]
```

| 노드 | 키 | 생성 시점 |
| --- | --- | --- |
| `Company` | `corp_code` | 공시와 뉴스가 같은 기업 노드를 공유합니다 |
| `Report` | `rcept_no` | 공시를 색인할 때 생성합니다. [`disclosure_graph.py`](../../app/services/disclosure_graph.py) |
| `Filer` | `name` | 지분공시(D)의 제출인이 대상 기업과 다를 때 생성합니다 |
| `Article` | `url` | 뉴스를 색인할 때 생성합니다. [`news_graph.py`](../../app/services/news_graph.py) |
| `Media` | `name` | 기사에 언론사 정보가 있을 때 생성합니다 |

공시 청크에서 `Report`를 찾을 때는 청크에 저장한 `rcept_no`를 씁니다. Text2Cypher 프롬프트에 이 그래프 스키마를 넣습니다.

## 질문에 맞는 근거 검색

```mermaid
flowchart TD
    q["질문"] --> h{"이전 대화가 있는가?"}
    h -->|"예"| rw["독립된 질문으로 다시 쓰기"]
    h -->|"아니요"| e
    rw --> e["질문 임베딩<br/>(bge-m3)"]
    e --> n{"질문에 뉴스·기사<br/>키워드가 있는가?"}
    n -->|"예"| vs1["벡터 검색 + NEWS 필터<br/>후보 200개 → top-k"]
    n -->|"아니요"| vs2["벡터 검색 상위 k개"]
    vs1 --> t2c
    vs2 --> t2c{"Text2Cypher<br/>그래프 조회가 필요한가?"}
    t2c -->|"Cypher 생성"| cy["읽기 전용 Cypher 실행"]
    t2c -->|"NONE"| vc["검색된 지분공시·뉴스 청크로<br/>관계 확장 (VectorCypher)"]
    cy -->|"실패·결과 없음"| vc
    cy --> ctx["근거 정리<br/>청크와 그래프 조회 결과"]
    vc --> ctx
    ctx --> llm["DeepSeek 답변"]
```

| 검색 단계 | 동작 |
| --- | --- |
| 뉴스 필터 | Neo4j에서 벡터 검색 후보 200개를 받고 뉴스만 남깁니다. 후보가 적으면 뉴스가 한 건도 남지 않을 수 있습니다 |
| Cypher 실행 | 정규식으로 쓰기 구문을 걸러낸 뒤 읽기 전용 세션에서 실행합니다 |
| VectorCypher | 그래프 조회가 실패하거나 결과가 없으면, 검색된 청크의 `rcept_no`와 `article_url`에 연결된 관계를 고정 쿼리로 조회합니다 |
| 에이전트 검색 | `search_disclosures`는 같은 벡터 검색 함수를 씁니다. 모델은 검색어를 바꿔 다시 검색할 수 있습니다 |
| Guardrails | 청크와 그래프 조회 결과에서 지시문으로 보이는 부분을 걷어낸 뒤 모델에 넘깁니다 |

## 코드 위치

| 하는 일 | 파일 |
| --- | --- |
| 공시 수집·색인 | [`app/services/company_report_index.py`](../../app/services/company_report_index.py) |
| 뉴스 수집·색인 | [`app/services/news_ingest.py`](../../app/services/news_ingest.py) |
| 벡터 저장·검색 | [`app/vector/neo4j_store.py`](../../app/vector/neo4j_store.py) |
| 질문 다시 쓰기, 검색, Text2Cypher, 답변 | [`app/services/company_chat.py`](../../app/services/company_chat.py) |

## 참고 자료

- [graphrag-tools-retriever](https://github.com/gongwon-nayeon/graphrag-tools-retriever) · 뉴스 그래프 스키마와 검색 도구를 묶는 구조를 참고했습니다
- [Neo4j 벡터 인덱스](https://neo4j.com/docs/cypher-manual/current/indexes/semantic-indexes/vector-indexes/) · 기업별 벡터 인덱스와 필터 검색의 기준입니다
- [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) · 임베딩 모델(1024차원)입니다
- [Open DART API 가이드](https://opendart.fss.or.kr/guide/main.do) · 공시 검색, 원문 파일, 재무 조회 API입니다
