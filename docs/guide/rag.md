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

### 측정 결과와 검증 범위

| 시점 | 확인한 것 | 결과 |
| --- | --- | --- |
| 최종 검토 수정 전 (2차 추출, 이력) | 그래프 규모 | `OWNS` 1,495개, `MEMBER_OF` 3,047개, 기업집단 14개 |
| 최종 검토 수정 전 | `kg-score` | 출자·계열 정밀도와 재현율 1.000, 지분율 일치 1.000 |
| 최종 검토 수정 전 | 답변 평가 (DeepSeek 에이전트) | 관계 질문 8개 5/8 → 7/8. 기존 64문항 48/64 → 42/64(기준 초과로 중단) → 검색 규칙 보완 후 48/64 |
| 수정 1 (`511bd65`) · 3차 재추출 | 그래프 규모 | 22/22 성공, `OWNS` 1,471개, 버린 행 96개 |
| 수정 1 · 3차 그래프 | 72문항 답변 평가 | 54/72. 기존 64문항 47/64(기준선 48, 회귀 기준 통과), 관계 질문 7/8(g0007 오답) |
| 수정 2 (`995276b`) · 4차 재추출 (후속 수정 전) | 그래프 규모 | 22/22 성공, `OWNS` 1,492개, `MEMBER_OF` 3,147개(모두 `domestic` 값), 기업집단 14개, 버린 행 76개 |
| 수정 2 · 4차 그래프 | `kg-score` | 출자·계열 정밀도와 재현율 1.000, 지분율 일치 1.000, 합격 |
| 수정 2 · 4차 그래프 | 관계 질문 8개 | 8/8 |
| 수정 2 | 전체 테스트 | 544개 통과, 11개 건너뜀 |

- 수정 1은 원문 대조를 이름 칸과 기말잔액 칸으로 좁혔습니다. 수정 전에는 출자 행 1,495건 중 25건이 뒤바뀐 칸이나 다른 열 숫자로도 통과했습니다(예: 현대차→Uveye, NAVER→컬리).
- 국내 계열사 수(`domestic`)는 각 보고서 요약표와 같습니다. 삼성 67, 현대차 74, LG 62, 한화 119, HD현대 30입니다.
- 수정 1 뒤 실제 보유 행 일부까지 빠져 삼성전자 경영참여 출자가 101개가 됐습니다(원문 요약표 102개). 수정 2는 원문 기말 칸이 빈 곳에 LLM이 채운 값을 행째 버리지 않고 값만 비웁니다(9건). 원문과 다른 숫자가 있는 행은 여전히 버립니다.
- 수정 2에서 Opus로 채점한 범위는 관계 질문 8개입니다. 64문항 전체의 마지막 Opus 결과는 수정 1에서 잰 47/64입니다. 두 그래프의 차이는 워치리스트 밖 출자 9건입니다.
- 남은 한계: q0011은 경로가 공시 검색으로 바뀌었지만 마지막 두 번의 64문항 실행에서 상세표 청크를 찾지 못했습니다. 수정 2에서 누락됐던 HD현대중공업 해외 계열회사 표는 후속 수정에서 다시 추출했습니다.
- 원본: 재추출 결과는 `.superpowers/sdd/2026-11-30-company-kg-extraction/extract_3.json`·`extract_4.json`(로컬, git 미추적), 평가는 `eval/runs/20261201-092830…`(관계 8, 3차), `20261201-093054…`(72문항, 3차), `20261201-101648…`(관계 8, 4차)입니다.

**후속 수정 (`bffd9fd`, 5차).** 22개 기업 재추출 결과 출자 1,491건과 계열 관계 3,435건(국내 여부 표시 전체), 기업집단 14개를 확인했습니다. HD현대중공업의 계열회사 행은 국내 30개, 해외 63개가 추출됐습니다. `kg-score`는 이전과 같은 골드셋 범위에서 합격했습니다. 72문항의 Opus 채점은 26개에서 중단됐고, 남은 답변을 포함해 Codex가 저장된 72개 답변을 정답셋과 대조한 결과는 55/72였습니다(기존 47/64, 관계 8/8). 같은 조건으로 다시 돌려 Opus로 모두 채점한 결과는 52/72(기존 44/64, 관계 8/8)로, 기존 64문항이 기준선 48에서 4문항 줄어 회귀 기준을 넘었습니다. 그래프 때문에 틀린 것으로 보이는 문항은 과거 보고서를 묻는데 그래프를 먼저 조회한 q0002입니다. 이후 질문 연도가 그래프 기준일보다 이르면 `query_ownership_graph`가 쿼리를 거절하도록 고쳤습니다(`b97a696`). 다시 잰 결과도 기존 44/64였지만, 오답으로 바뀐 문항 중 그래프를 실행한 것은 없었습니다. [채점 범위 및 결과 파일](evaluation.md#채점-한도로-미채점된-실행의-처리)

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
| 에이전트 관계 조회 | `query_ownership_graph` 설명에 스키마와 Cypher 예시(여러 단계 출자 `OWNS*1..3`, 순환출자, 역방향 보유, 같은 기업집단)를 넣었습니다. 지분율은 기준일(`as_of`)·출처(`rcept_no`)와 함께 답하게 합니다. 그래프는 최신 사업보고서 1건의 기말 값만 담으므로, 과거 연도·특정 보고서나 기초·기말 변동을 묻는 질문은 `search_disclosures`로 원문을 찾게 합니다 |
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
