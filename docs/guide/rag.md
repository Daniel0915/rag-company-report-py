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
    dart -->|"사업보고서 계열회사·타법인출자 표<br/>DeepSeek 추출 + 원문 대조"| g3[("Neo4j 그래프<br/>OWNS · MEMBER_OF")]
```

| 항목 | 내용 |
| --- | --- |
| 기업 | 색인 대상은 워치리스트의 22개 기업입니다. [`app/watchlist.py`](../../app/watchlist.py) |
| 인덱스 | 기업마다 `company-report-index-{corp_code}`를 씁니다. 뉴스는 `doc_type=NEWS`로 구분합니다 |
| 중복 방지 | 이미 처리한 공시 접수번호와 기사 URL은 건너뜁니다 |
| 그래프 생성 | 색인할 때 DART 공시 목록과 기사 메타데이터로 관계를 만듭니다. 기업 간 출자·계열 관계는 따로 `extract-graph` 명령으로 사업보고서 표에서 뽑습니다(아래 "기업 관계 추출") |

## 그래프 스키마

```mermaid
flowchart LR
    Filer(("Filer<br/>제출인")) -->|"DISCLOSED<br/>공시 제출"| Report(("Report<br/>공시"))
    Report -->|"FILED_BY<br/>제출 대상"| Company(("Company<br/>기업"))
    Media(("Media<br/>언론사")) -->|"PUBLISHED<br/>기사 발행"| Article(("Article<br/>기사"))
    Article -->|"ABOUT<br/>관련 기업"| Company
    Article -->|"HAS_CHUNK"| Chunk[["뉴스 청크<br/>벡터"]]
    Company -->|"OWNS<br/>기말 지분율"| Company2(("Company<br/>출자 대상"))
    Company -->|"MEMBER_OF<br/>계열 소속"| Group(("BusinessGroup<br/>기업집단"))
```

| 노드 | 키 | 생성 시점 |
| --- | --- | --- |
| `Company` | `corp_code` | 공시와 뉴스가 같은 기업 노드를 공유합니다 |
| `Report` | `rcept_no` | 공시를 색인할 때 생성합니다. [`disclosure_graph.py`](../../app/services/disclosure_graph.py) |
| `Filer` | `name` | 지분공시(D)의 제출인이 대상 기업과 다를 때 생성합니다 |
| `Article` | `url` | 뉴스를 색인할 때 생성합니다. [`news_graph.py`](../../app/services/news_graph.py) |
| `Media` | `name` | 기사에 언론사 정보가 있을 때 생성합니다 |
| `Company` (워치리스트 밖) | `name_key` | 출자 대상이나 계열회사로 나온 회사입니다. `corp_code`가 없습니다 |
| `BusinessGroup` | `name_key` | 계열회사 요약표의 기업집단 이름입니다. "LG"와 "LG계열"은 같은 키입니다 |

| 관계 | 속성 | 뜻 |
| --- | --- | --- |
| `OWNS` | `ratio`, `shares`, `book_value`, `purpose`, `share_class`, `as_of`, `rcept_no` | 타법인출자 현황(상세)의 **기말** 지분율(%)·수량·장부가액(백만원). 출자한 회사 → 출자받은 회사. 우선주 행(`삼성전자우`, `Tekion(우선주)`)은 같은 회사 노드로 가는 두 번째 관계이고 `share_class`가 `우선주`입니다 |
| `MEMBER_OF` | `listed`, `domestic`, `as_of`, `rcept_nos` | 계열회사 현황(상세)의 소속. 여러 보고서가 같은 회사를 나열하면 관계 하나에 출처를 모읍니다. `domestic`은 국내 법인등록번호가 있으면 true, 해외 법인이면 false입니다. 보고서 요약표의 계열회사 수는 회사에 따라 해외 법인을 포함하므로(SK·LS·신한·F&F는 포함, 삼성·현대차·LG·한화·HD현대는 국내만) 국내와 전체를 나눠 셉니다 |

공시 청크에서 `Report`를 찾을 때는 청크에 저장한 `rcept_no`를 씁니다. Text2Cypher 프롬프트에 이 그래프 스키마를 넣습니다.

## 기업 관계 추출

공시 본문에서 LLM으로 기업 간 관계를 뽑는 단계입니다. 대상은 기업마다 최신 사업보고서 1건의 세 섹션입니다.

```mermaid
flowchart LR
    r["최신 사업보고서<br/>원문 없으면 직전 건"] --> s["세 섹션 고르기<br/>계열회사 등에 관한 사항 · 계열회사 현황(상세) · 타법인출자 현황(상세)"]
    s --> sp["표 나누기<br/>조각마다 머리글 반복 · 4,000토큰 · 100행"]
    sp --> llm["DeepSeek JSON 추출<br/>추론 끔 · temperature 0"]
    llm --> v["원문 대조<br/>이름 = 이름 칸 · 숫자 = 기말 칸"]
    v --> w[("Neo4j<br/>기업 단위로 교체")]
```

| 단계 | 규칙 |
| --- | --- |
| 실행 | `python -m app.ingest extract-graph [--corp CORP_CODE] [--dry-run]`. 주간 수집과는 따로 손으로 돌립니다 |
| 이름 맞추기 | `(주)`, `㈜`, `주식회사`, 공백, 셀 주석(`(주1)`, `(*5)`, `(종목코드 …)`)을 뗀 `name_key`로 같은 회사를 묶습니다. 워치리스트 기업은 별칭표로 기존 노드에 붙습니다. 전각 `（주）`와 `( 주 )`도 회사 표시로 봅니다. 워치리스트 기업 노드의 `name_key`는 보고서 표기와 상관없이 공식 이름에서 만듭니다. 기업집단 이름은 "계열"·"그룹" 접미사를 떼고 영문·한글 표기(SK·에스케이, LG·엘지 등)를 한 키로 맞춥니다 |
| 버리는 행 | 원문 이름 칸(출자 표는 첫 칸, 계열 표는 법인등록번호·소재국 앞 칸)에 없는 이름, 표 머리글·구분 단어(상장, 합계, 기타 등), 기말잔액 칸(수량·지분율·장부가액)과 다른 숫자(기초 값이나 뒤바뀐 칸), 0~100 밖 지분율, 서로 다른 중복 출자 행, 원문 기말 칸이 모두 비어 보유하지 않는 출자 행. 원문 기말 칸이 비었는데 LLM이 다른 칸 값을 채운 경우(예: 수량 칸에 지분율)는 그 값만 비우고 행은 남깁니다. 기업집단 이름이 요약표 칸에 없으면 계열 관계를 쓰지 않습니다. 버린 수와 이유는 실행 결과 JSON에 남습니다 |
| 다시 실행 | 같은 기업의 이전 `OWNS`를 지우고, `MEMBER_OF`에서는 그 기업 보고서의 출처만 뺍니다. 관계가 없어진 워치리스트 밖 회사는 지웁니다 |
| 채점 | `python -m app.eval kg-score`. `eval/kg_gold.yaml`의 워치리스트 기업 간 출자 10개, 같은 기업집단 쌍 15개와 비교합니다 |

### 측정 결과

2026-12-01 최종 그래프와 최신 코드(`b97a696`)로 측정한 결과입니다.

| 확인한 것 | 결과 |
| --- | --- |
| 추출 | 22/22 성공. `OWNS` 1,491개, `MEMBER_OF` 3,435개(모든 관계에 `domestic` 값 기록), 기업집단 14개를 저장했고, 행 84개를 제외했습니다 |
| `kg-score` | 출자·계열 관계의 정밀도와 재현율은 1.000, 지분율 일치율은 1.000입니다 |
| 국내 계열사 수 | 보고서 요약표와 일치합니다(삼성 67, 현대차 74, LG 62, 한화 119, HD현대 30). HD현대중공업 보고서에서는 해외 계열사 63개도 추출했습니다 |
| 관계 질문 8개 | 정답은 8/8이며, 8문항 모두 `query_ownership_graph`를 호출했습니다 |
| 기존 64문항 | 정답 수는 44/64(기준선 48/64)로 줄어 회귀 기준(2문항 이하 감소)을 넘었습니다 |

- 기준선에서 맞혔다가 이번 실행에서 틀린 8문항 중 그래프 도구를 호출한 것은 q0002뿐입니다. 과거 연도를 묻는 문항이어서 도구가 쿼리 실행을 거절했습니다. 나머지 7문항은 검색이나 답변 단계에서 결과가 달라졌습니다.
- q0011(2024년 장부가액)은 공시 검색으로 처리하지만 상세표 청크를 놓치는 경우가 많습니다. 삼성SDI처럼 워치리스트에 없는 기업의 출자 내역은 그래프에서 조회할 수 없습니다.

### 추출 규칙을 다듬은 과정

| 순서 | 바꾼 것 | 이유 |
| --- | --- | --- |
| 1 | 추출 요청에서 추론을 끄고 표 조각당 최대 100행으로 제한 | `deepseek-flash`가 출력 한도를 추론에 모두 써서 17개 기업의 추출에 실패함 |
| 2 | 과거 연도나 특정 보고서를 묻는 질문을 공시 검색으로 보내도록 규칙 추가 | 그래프 연결 직후 기존 64문항의 정답 수가 48→42로 줄었고, q0011에서는 2025년 그래프 값으로 2024년 질문에 답함 |
| 3 | 원문 대조 범위를 이름 칸과 기말잔액 칸으로 제한 (`511bd65`) | 같은 행의 어느 숫자와 일치해도 통과했기 때문에, 출자 1,495건 중 25건에 뒤바뀐 칸이나 다른 열의 숫자가 들어감(예: 현대차→Uveye) |
| 4 | 원문의 기말잔액 칸이 비어 있으면 LLM이 채운 값만 지우고 행은 유지 (`995276b`) | 3번 수정 후 실제 보유 중인 출자 행도 빠져 삼성전자의 경영참여 출자가 102개에서 101개로 줄어듦 |
| 5 | 워치리스트 키에 공식 이름 사용, 우선주 구분, 해외 계열사 표 추출 (`bffd9fd`) | 이름 표기가 달라 같은 기업이 별도 노드로 저장됐고, HD현대중공업의 해외 계열사가 누락됨 |
| 6 | 질문의 연도가 그래프 기준일보다 이르면 도구가 쿼리 실행을 거절 (`b97a696`) | 2번에서 프롬프트 규칙을 추가했지만 q0002에서 모델이 그래프를 먼저 조회함 |

단계별 측정값과 결과 파일은 품질 개선 이력에 기록했습니다. [RAG 품질 개선 이력](../rag-quality-history.md)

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
| 에이전트 관계 조회 | `query_ownership_graph` 설명에 스키마와 Cypher 예시(여러 단계 출자 `OWNS*1..3`, 순환출자, 역방향 보유, 같은 기업집단 국내·전체 수)를 넣었습니다. 지분율은 기준일(`as_of`)·출처(`rcept_no`)와 함께 답하게 합니다. 질문의 연도가 그래프 기준일보다 이르면 쿼리를 실행하지 않고 `search_disclosures`로 원문을 찾으라는 결과를 돌려줍니다. 결과가 비면 "그래프에 없다고 관계가 없는 것은 아니다"라는 범위 안내를 붙입니다 |
| Guardrails | 청크와 그래프 조회 결과에서 지시문으로 보이는 부분을 걷어낸 뒤 모델에 넘깁니다 |

## 코드 위치

| 하는 일 | 파일 |
| --- | --- |
| 공시 수집·색인 | [`app/services/company_report_index.py`](../../app/services/company_report_index.py) |
| 뉴스 수집·색인 | [`app/services/news_ingest.py`](../../app/services/news_ingest.py) |
| 벡터 저장·검색 | [`app/vector/neo4j_store.py`](../../app/vector/neo4j_store.py) |
| 질문 다시 쓰기, 검색, Text2Cypher, 답변 | [`app/services/company_chat.py`](../../app/services/company_chat.py) |
| 기업 관계 추출·검증·저장·채점 | [`app/kg/`](../../app/kg/) |

## 참고 자료

- [graphrag-tools-retriever](https://github.com/gongwon-nayeon/graphrag-tools-retriever) · 뉴스 그래프 스키마와 검색 도구를 묶는 구조를 참고했습니다
- [Neo4j 벡터 인덱스](https://neo4j.com/docs/cypher-manual/current/indexes/semantic-indexes/vector-indexes/) · 기업별 벡터 인덱스와 필터 검색의 기준입니다
- [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) · 임베딩 모델(1024차원)입니다
- [Neo4j GraphRAG for Python: Knowledge Graph Builder](https://neo4j.com/docs/neo4j-graphrag-python/current/user_guide_kg_builder.html) · 스키마를 고정해 LLM으로 그래프를 뽑는 방식의 기준입니다
- [Open DART API 가이드](https://opendart.fss.or.kr/guide/main.do) · 공시 검색, 원문 파일, 재무 조회 API입니다
