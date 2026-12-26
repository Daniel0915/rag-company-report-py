# RAG Retrieval and Graph

[한국어 버전](rag.md)

Indexes disclosures and news, and finds evidence for questions through vector search and graph queries.

## Storing disclosures, news, and PDFs

```mermaid
flowchart LR
    dart["DART disclosures<br/>document.xml"] --> split1["Split into sections by table of contents"]
    news["Naver News<br/>search results · article pages"] --> split2["Split article body into chunks"]
    pdf["PDF upload in the admin screen"] --> split3["Extract text, then split into chunks"]
    split1 --> emb["Embed with Ollama bge-m3<br/>1024 dimensions"]
    split2 --> emb
    split3 --> emb
    emb --> vec[("Per-company Neo4j<br/>vector index")]
    dart -->|"Disclosure list metadata"| g[("Neo4j graph<br/>Company · Report · Filer")]
    news -->|"Article metadata"| g2[("Neo4j graph<br/>Article · Media")]
    dart -->|"Affiliate and other-corporation investment tables in business reports<br/>DeepSeek extraction + source check"| g3[("Neo4j graph<br/>OWNS · MEMBER_OF")]
```

| Item | Details |
| --- | --- |
| Companies | The indexing targets are the 22 companies on the watchlist. [`app/watchlist.py`](../../app/watchlist.py) |
| Index | Each company uses `company-report-index-{corp_code}`. News is distinguished by `doc_type=NEWS` |
| Deduplication | Disclosure receipt numbers and article URLs that have already been processed are skipped |
| Graph creation | During indexing, relationships are created from the DART disclosure list and article metadata. Inter-company investment and affiliate relationships are extracted separately from business report tables with the `extract-graph` command (see "Extracting company relationships" below) |

## Graph schema

```mermaid
flowchart LR
    Filer(("Filer<br/>submitter")) -->|"DISCLOSED<br/>submitted disclosure"| Report(("Report<br/>disclosure"))
    Report -->|"FILED_BY<br/>subject company"| Company(("Company<br/>company"))
    Media(("Media<br/>media outlet")) -->|"PUBLISHED<br/>published article"| Article(("Article<br/>article"))
    Article -->|"ABOUT<br/>related company"| Company
    Article -->|"HAS_CHUNK"| Chunk[["News chunk<br/>vector"]]
    Company -->|"OWNS<br/>end-of-period stake"| Company2(("Company<br/>investee"))
    Company -->|"MEMBER_OF<br/>group membership"| Group(("BusinessGroup<br/>business group"))
```

| Node | Key | When created |
| --- | --- | --- |
| `Company` | `corp_code` | Disclosures and news share the same company node |
| `Report` | `rcept_no` | Created when a disclosure is indexed. [`disclosure_graph.py`](../../app/services/disclosure_graph.py) |
| `Filer` | `name` | Created when the submitter of an equity disclosure (D) differs from the subject company |
| `Article` | `url` | Created when news is indexed. [`news_graph.py`](../../app/services/news_graph.py) |
| `Media` | `name` | Created when an article has media outlet information |
| `Company` (outside the watchlist) | `name_key` | A company that appears as an investee or affiliate. It has no `corp_code` |
| `BusinessGroup` | `name_key` | The business group name from the affiliate summary table. "LG" and "LG계열" map to the same key |

| Relationship | Properties | Meaning |
| --- | --- | --- |
| `OWNS` | `ratio`, `shares`, `book_value`, `purpose`, `share_class`, `as_of`, `rcept_no` | The **end-of-period** stake (%), share count, and book value (KRW million) from the investments in other corporations (detailed) table. Investing company → investee company. Preferred-share rows (`삼성전자우`, `Tekion(우선주)`) are a second relationship to the same company node, with `share_class` set to `우선주` (preferred shares) |
| `MEMBER_OF` | `listed`, `domestic`, `as_of`, `rcept_nos` | Membership from the affiliate status (detailed) table. When multiple reports list the same company, their sources are collected on a single relationship. `domestic` is true if the company has a Korean corporate registration number and false if it is an overseas entity. Because the affiliate count in a report's summary table includes overseas entities for some companies (SK, LS, Shinhan, and F&F include them; Samsung, Hyundai Motor, LG, Hanwha, and HD Hyundai count domestic entities only), domestic and total counts are tallied separately |

When finding the `Report` for a disclosure chunk, the `rcept_no` stored on the chunk is used. This graph schema is included in the Text2Cypher prompt.

## Extracting company relationships

This step uses an LLM to extract inter-company relationships from disclosure text. The targets are three sections of the single latest business report for each company.

```mermaid
flowchart LR
    r["Latest business report<br/>previous one if source text is missing"] --> s["Pick three sections<br/>Matters concerning affiliates, etc. · Affiliate status (detailed) · Investments in other corporations (detailed)"]
    s --> sp["Split tables<br/>repeat header in each chunk · 4,000 tokens · 100 rows"]
    sp --> llm["DeepSeek JSON extraction<br/>reasoning off · temperature 0"]
    llm --> v["Source check<br/>names = name column · numbers = end-of-period columns"]
    v --> w[("Neo4j<br/>replaced per company")]
```

| Step | Rule |
| --- | --- |
| Run | `python -m app.ingest extract-graph [--corp CORP_CODE] [--dry-run]`. Run manually, separately from the weekly collection |
| Name matching | Rows for the same company are grouped under a `name_key` with `(주)`, `㈜`, `주식회사`, whitespace, and cell annotations (`(주1)`, `(*5)`, `(종목코드 …)`) removed. Watchlist companies attach to existing nodes via the alias table. Full-width `（주）` and `( 주 )` are also treated as company markers. The `name_key` of a watchlist company node is built from its official name, regardless of how the report writes it. Business group names drop the "계열" (affiliates) and "그룹" (group) suffixes, and Latin and Hangul spellings (SK·에스케이, LG·엘지, etc.) are normalized to a single key |
| Discarded rows | Names not present in the source name column (the first column for investment tables; the column before the corporate registration number and country for affiliate tables); table headers and category words (상장 (listed), 합계 (total), 기타 (other), etc.); numbers that differ from the end-of-period balance columns (share count, stake, book value), such as beginning-of-period values or swapped columns; stakes outside 0–100; conflicting duplicate investment rows; and investment rows whose source end-of-period columns are all empty, meaning the stake is no longer held. When a source end-of-period column is empty but the LLM filled in a value from another column (e.g., a stake in the share count column), only that value is cleared and the row is kept. If the business group name is not in the summary table columns, affiliate relationships are not written. The number of discarded rows and the reasons are recorded in the run result JSON |
| Re-run | Deletes the company's previous `OWNS` relationships, and removes only the sources from that company's reports from `MEMBER_OF`. Companies outside the watchlist that are left with no relationships are deleted |
| Scoring | `python -m app.eval kg-score`. Compares against the 10 investments between watchlist companies and 15 same-business-group pairs in `eval/kg_gold.yaml` |

### Measurement results

Results measured with the final graph as of 2026-12-01 and the latest code (`b97a696`).

| What was checked | Result |
| --- | --- |
| Extraction | 22/22 succeeded. Stored 1,491 `OWNS` and 3,435 `MEMBER_OF` relationships (with a `domestic` value recorded on every relationship) and 14 business groups; 84 rows were excluded |
| `kg-score` | Precision and recall for investment and affiliate relationships are 1.000, and the stake match rate is 1.000 |
| Domestic affiliate counts | Match the report summary tables (Samsung 67, Hyundai Motor 74, LG 62, Hanwha 119, HD Hyundai 30). 63 overseas affiliates were also extracted from the HD Hyundai Heavy Industries report |
| 8 relationship questions | 8/8 correct, and all 8 questions called `query_ownership_graph` |
| Existing 64 questions | Correct answers dropped to 44/64 (baseline 48/64), exceeding the regression threshold (a drop of 2 questions or fewer) |

- Of the 8 questions that were correct in the baseline but wrong in this run, only q0002 called the graph tool. It asked about a past year, so the tool refused to run the query. For the other 7 questions, results differed at the retrieval or answer stage.
- q0011 (2024 book value) is handled by disclosure search, but it often misses the detailed table chunk. Investment details for companies not on the watchlist, such as Samsung SDI, cannot be queried from the graph.

### How the extraction rules were refined

| Order | Change | Reason |
| --- | --- | --- |
| 1 | Turned off reasoning in extraction requests and capped each table chunk at 100 rows | `deepseek-flash` spent its entire output limit on reasoning, so extraction failed for 17 companies |
| 2 | Added a rule routing questions about past years or specific reports to disclosure search | Right after the graph was connected, correct answers on the existing 64 questions dropped from 48 to 42, and q0011 answered a 2024 question with 2025 graph values |
| 3 | Limited the source check to the name column and end-of-period balance columns (`511bd65`) | A row passed if it matched any number in the same row, so 25 of 1,495 investments contained swapped columns or numbers from other columns (e.g., Hyundai Motor→Uveye) |
| 4 | When the source end-of-period balance column is empty, clear only the LLM-filled value and keep the row (`995276b`) | After fix 3, investment rows that were actually held were also dropped, reducing Samsung Electronics' management-participation investments from 102 to 101 |
| 5 | Used official names for watchlist keys, distinguished preferred shares, and extracted overseas affiliate tables (`bffd9fd`) | Different name spellings caused the same company to be stored as separate nodes, and HD Hyundai Heavy Industries' overseas affiliates were missing |
| 6 | The tool refuses to run a query when the question's year is earlier than the graph's reference date (`b97a696`) | Despite the prompt rule added in step 2, the model queried the graph first on q0002 |

Step-by-step measurements and result files are recorded in the quality improvement history. [RAG quality improvement history](../rag-quality-history.en.md)

## Retrieving evidence for a question

```mermaid
flowchart TD
    q["Question"] --> al["Company aliases to official names<br/>(삼전 → 삼성전자)"]
    al --> h{"Is there a previous conversation?"}
    h -->|"Yes"| rw["Rewrite as a standalone question<br/>→ match aliases again"]
    h -->|"No"| e
    rw --> e["Question embedding<br/>(bge-m3)"]
    e --> n{"Does the question contain<br/>news/article keywords?"}
    n -->|"Yes"| vs1["Vector search + NEWS filter<br/>200 candidates → top-k"]
    n -->|"No"| vs2["Vector search top k"]
    vs1 --> t2c
    vs2 --> t2c{"Text2Cypher<br/>Is a graph query needed?"}
    t2c -->|"Generate Cypher"| cy["Run read-only Cypher"]
    t2c -->|"NONE"| vc["Expand relationships from retrieved<br/>equity disclosure and news chunks (VectorCypher)"]
    cy -->|"Failure · no results"| vc
    cy --> ctx["Assemble evidence<br/>chunks and graph query results"]
    vc --> ctx
    ctx --> llm["DeepSeek answer"]
```

| Retrieval step | Behavior |
| --- | --- |
| Company alias matching | Replaces market aliases in the question with official names using a code dictionary. See [Matching company aliases](#matching-company-aliases) below |
| News filter | Fetches 200 vector search candidates from Neo4j and keeps only news. If there are too few candidates, no news may remain |
| Cypher execution | Filters out write clauses with regular expressions, then runs the query in a read-only session |
| VectorCypher | If the graph query fails or returns no results, a fixed query retrieves the relationships connected to the retrieved chunks' `rcept_no` and `article_url` |
| Agent search | `search_disclosures` uses the same vector search function. The model can change the search query and search again |
| Agent relationship query | The `query_ownership_graph` description includes the schema and Cypher examples (multi-hop investment `OWNS*1..3`, circular shareholding, reverse ownership, and domestic/total counts within the same business group). Stakes must be reported together with the reference date (`as_of`) and source (`rcept_no`). If the question's year is earlier than the graph's reference date, the tool does not run the query and instead returns a result telling the model to find the source text with `search_disclosures`. If the result is empty, it appends a scope notice: "그래프에 없다고 관계가 없는 것은 아니다" (absence from the graph does not mean the relationship does not exist) |
| Guardrails | Strips parts that look like instructions from chunks and graph query results before passing them to the model |

### Matching company aliases

Even if an LLM was trained on the sentence "삼성전자를 줄여서 삼전이라 부른다" ("Samsung Electronics is called 삼전 for short"), it cannot reliably recall "Which company is 삼전?" This is known as the reversal curse. Even when the model gets it right, putting `name:'삼전'` in Cypher returns 0 results. So alias resolution is not left to the model; it is done with a fixed dictionary in [`app/company_alias.py`](../../app/company_alias.py).

| Rule | Behavior |
| --- | --- |
| Names replaced | Only the market aliases in `MARKET_ALIASES` are replaced with official names (삼전 → 삼성전자, 하닉 → SK하이닉스, 현차 → 현대자동차, 엔솔 → LG에너지솔루션, etc., covering 14 companies) |
| Names not replaced | Official names and disclosure-style spellings (삼성생명보험, KB금융지주, 에스케이하이닉스, 네이버) appear verbatim in disclosure text, so they are left as-is and only counted as mentioned companies |
| Ambiguous aliases | Terms that apply to multiple companies, such as "삼성", "현대", and "LG", are not included. If a single alias maps to two companies, an error is raised when the module is loaded |
| Leading boundary | No replacement if the character immediately before the alias is Hangul, a Latin letter, or a digit. A longer name for the same company written with a space, such as "SK 하이닉스", is also left as-is |
| Trailing boundary | Replaced only when the alias is immediately followed by the end of the sentence, whitespace or a symbol, or one of a predefined set of particles ("삼전이", "삼전에서는", "삼전이야?"). Other company names that begin with an alias, such as "현대차증권", "삼성바이오에피스", and "하나금융투자", are not changed. Run-together words such as "삼전실적" fail on the side of not being replaced |
| Where applied | On both the default path and the agent path, the question is rewritten right after it passes the input Guardrails, and a question rewritten from the previous conversation is processed once more. The question shown on screen and the stored conversation history remain unchanged |
| Other company codes | On the agent path, when a watchlist company other than the current company appears in the question, "질문에 언급된 다른 기업: 삼성전자(corp_code=00126380)" ("Other companies mentioned in the question: Samsung Electronics (corp_code=00126380)") is appended to the system prompt so the model can pass that code to tools |

Particles are kept as written, so "하닉이랑" becomes "SK하이닉스이랑". The evaluation runner (`app/eval/runner.py`) does not go through `chat()`, so alias replacement is not applied there. Applying it to the 144 questions and answers in the 72-question gold set changes only one: "현대차 그룹".

## Code locations

| Task | File |
| --- | --- |
| Disclosure collection and indexing | [`app/services/company_report_index.py`](../../app/services/company_report_index.py) |
| News collection and indexing | [`app/services/news_ingest.py`](../../app/services/news_ingest.py) |
| Vector storage and search | [`app/vector/neo4j_store.py`](../../app/vector/neo4j_store.py) |
| Company alias matching | [`app/company_alias.py`](../../app/company_alias.py) |
| Question rewriting, retrieval, Text2Cypher, answering | [`app/services/company_chat.py`](../../app/services/company_chat.py) |
| Company relationship extraction, validation, storage, and scoring | [`app/kg/`](../../app/kg/) |

## References

- [graphrag-tools-retriever](https://github.com/gongwon-nayeon/graphrag-tools-retriever) · Referenced for the structure that combines the news graph schema with retrieval tools
- [Neo4j vector indexes](https://neo4j.com/docs/cypher-manual/current/indexes/semantic-indexes/vector-indexes/) · The reference for per-company vector indexes and filtered search
- [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3) · The embedding model (1024 dimensions)
- [Neo4j GraphRAG for Python: Knowledge Graph Builder](https://neo4j.com/docs/neo4j-graphrag-python/current/user_guide_kg_builder.html) · The reference for extracting a graph with an LLM using a fixed schema
- [Open DART API guide](https://opendart.fss.or.kr/guide/main.do) · APIs for disclosure search, original document files, and financial data lookup
