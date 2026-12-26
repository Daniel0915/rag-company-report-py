# Extracting a Company Relationship Graph from Disclosure Text (GraphRAG)

[한국어 버전](2026-11-30-company-kg-extraction-design.md)

2026-11-30 · Status: Approved (2026-11-30)

## Why

The current graph is built only from DART list metadata (disclosure number, filer) and news metadata. Disclosure text is split into chunks and goes only into the vector index (`docs/guide/rag.md`, section "그래프 생성 과정" (Graph generation process)). As a result, the system cannot answer questions about connections between companies, such as "Which affiliates does Samsung Life hold stakes in, directly or indirectly?" or "What is the circular shareholding loop in the Hyundai Motor group?"

The user's goal is **to try GraphRAG using connections between companies**. The core idea is to implement and experience, first-hand, the process of an LLM building a graph from disclosure text. That graph is used to answer relationship questions, and its effect is verified with numbers.

## Current data (checked 2026-11-30)

- There are 490,000 disclosure chunks. There are 63 business reports covering 22 companies.
- The relationships live in tables within the business reports.
  - `2. 계열회사 현황(상세)` (Affiliate status (detailed)): rows of `상장여부 | 회사수 | 기업명 | 법인등록번호` (listing status | number of companies | company name | corporate registration number). Present for all 22 companies.
  - `3. 타법인출자 현황(상세)` (Investments in other corporations (detailed)): rows of `법인명 | 상장여부 | 최초취득일자 | 출자목적 | … | 기말잔액(수량, 지분율, 장부가액) | …` (corporation name | listing status | initial acquisition date | investment purpose | … | ending balance (shares, ownership ratio, book value) | …). Present for all 22 companies.
  - `IX. 계열회사 등에 관한 사항` (Matters concerning affiliates, etc.): its summary table contains the business group name (e.g., `F&F`) and the number of affiliates.
- A plain string search over just the two detailed sections finds 41 connections among watchlist companies. They belong to the Samsung (C&T → Life → Electronics → Electro-Mechanics and Biologics), Hyundai Motor (Hyundai Motor → Kia → Mobis → Hyundai Motor, circular), SK (Square → Hynix), and LG (Electronics ↔ Energy Solution) groups.
- The investments-in-other-corporations section is split into an average of 5 and a maximum of 37 chunks per business report. Later chunks have no table header. Chunk IDs are UUIDs, so chunk order cannot be reconstructed from the DB.
- There is no cache of the original XML. It can be re-fetched with `DartApiClient.fetch_document(rcept_no)`.

## Goals

1. Build a company relationship graph by having an LLM read the three sections of **the latest business report** for each company (22 reports).
2. Have the agent query this graph through the existing `query_ownership_graph` tool (Text2Cypher) to answer relationship questions.
3. Measure and record extraction accuracy and question accuracy.

## Non-goals

- Extracting supply, partnership, or competitive relationships from narrative text (business description, news). This will be addressed as a next step after seeing these results (approach C).
- Building a time series of ownership changes from past business reports. Only the latest report per company is used.
- Executive interlocks (person nodes) and notes on investments in subsidiaries (these are financial statement notes, and their section names vary).
- Hooking this into the weekly automatic ingest. This time, only a manually run command is built.
- Microsoft GraphRAG–style community summaries and global search.
- Changes to `expand_retrieved_context` in the default (non-agent) answer path, and graph visualization in the UI.
- A `MENTIONS` relationship linking chunks to companies. Nothing would traverse it this time. Chunk nodes have a different label per company and carry embeddings, so letting Text2Cypher traverse them would need a separate design. Source evidence can be found through the relationship's `rcept_no` and the section title.

## What counts as failure

- **Wrong ownership ratios or nonexistent relationships appearing in answers.** This is worse than having nothing.
- The number of correct answers on the existing gold set dropping by more than 2 questions (the same criterion used when external MCP was introduced).

## Approaches

| Approach | Description | Pros and cons | Decision |
| --- | --- | --- | --- |
| A. Rule-based table reading | Read table rows with code to build the graph | Accurate and free. But it skips the GraphRAG experience of building a graph with an LLM, and table formats that differ by company add more exception handling | Not chosen |
| **B. LLM extraction, per section, fixed schema** | Give the LLM a whole section and have it extract only predefined nodes and relationships | The GraphRAG experience matches the goal, and the tables hold the ground truth, so results can be scored. Cost is a few hundred won for 22 reports | **Chosen by user** |
| C. Hybrid of A and narrative LLM extraction | Read ownership with rules, and have the LLM extract supply and partnership relationships from text | Richest graph, but more than twice the work, and narrative relationships have no ground truth | Deferred until after B |

## Design

### Graph schema (additions)

```
(:Company {corp_code?, name, name_key, reg_no?})       // Reuses the existing Company node
(:BusinessGroup {name, name_key})
(:Company)-[:MEMBER_OF {listed, as_of, rcept_nos}]->(:BusinessGroup)
(:Company)-[:OWNS {ratio, shares?, book_value?, purpose?, as_of, rcept_no}]->(:Company)
```

- `OWNS`: the **ending** ownership ratio (%) and book value (KRW million) from the investments-in-other-corporations table. The arrow points from the investing company to the investee. Each investment relationship comes from only one report by the investing company, so it has a single source `rcept_no`.
- `MEMBER_OF`: links the companies in the affiliate table to the business group name from the IX summary table. Several reports list the same affiliates (as with the 5 Samsung affiliates), so there is **only one relationship per company–business group pair**, and the reports supporting it are stored in the `rcept_nos` list. `as_of` is the most recent reference date. Business groups are also `MERGE`d by `name_key`.
- `as_of` is the table's reference date, and `rcept_no`/`rcept_nos` are the source disclosures. When stating an ownership ratio, the answer can cite the source alongside it.
- If the same investee appears in two or more rows of one table (not the case in current data), both rows are discarded and counted as "duplicate rows" in the run output. Reading rows broken across lines (lines containing only number fragments) as a continuation of the preceding row is the LLM's job.

### Matching company names (entity normalization)

- `name_key`: the name with `(주)`, `㈜`, `주식회사`, whitespace, and case stripped. Non-watchlist companies are `MERGE`d by `name_key`.
- Watchlist companies are looked up through an alias table (e.g., `에스케이하이닉스` → SK하이닉스, `엘지전자` → LG전자) and attached to the existing `Company {corp_code}` node. `name_key` is filled in on existing nodes.
- Corporate registration numbers from the affiliate table are stored as `reg_no`. Cases with the same `reg_no` but a different `name_key` are counted separately in the measurement results. They are not merged automatically.
- The same company with differing Korean and English names (e.g., an overseas subsidiary) may end up as separate nodes. This is left as a known limitation for now.

### Extraction process

1. For each company, select the `rcept_no` of the latest `사업보고서` (business report) from Neo4j `Report` (the amended version, if it is an amended disclosure).
2. Fetch the original with `fetch_document` and read the sections with `DartXmlDocumentReader`. Obtain the **full text** of the three sections.
3. If a section is long (the token threshold is decided during implementation), split it by rows, and **re-attach the table header and reference date to each piece.**
4. Give DeepSeek (`OpenAICompatClient`, temperature 0, JSON output) the schema and the section, and receive a list of rows.
5. Validate, then store.
   - Check the output format with pydantic.
   - Check that ownership ratios are in the 0–100 range.
   - **Check that the company name actually appears in the original section text**, and discard it if not (preventing fabricated relationships).
   - **Check that the ownership ratio and book value appear as numbers in the original row containing that company name (including continuation lines if the row is split)**, and discard them if not. The LLM structures the table; the code only cross-checks that the values the LLM produced exist in the original. This differs from approach A, which reads tables by rules.
   - Record the number of discarded rows and the reasons in the run output.
6. Storage must be idempotent across repeated runs.
   - `OWNS`: delete all extracted relationships going out from that company to its investees, then create them anew.
   - `MEMBER_OF`: remove this report from `rcept_nos` on every relationship, delete any relationship whose list becomes empty, then add back from this run's results. Relationships supported by other reports remain.
   - Delete non-watchlist `Company` nodes and `BusinessGroup` nodes left with no relationships after this cleanup.

### How to run

- `python -m app.ingest extract-graph [--corp <corp_code>] [--dry-run]`
- `--dry-run` does not write to Neo4j; it only prints extraction and validation results.
- DART call spacing follows the existing `REQUEST_INTERVAL_SECONDS`.

### Wiring into answers

- Add the new nodes and relationships to the schema in `CYPHER_ROUTER_PROMPT_TEMPLATE` in `company_chat.py`. `GRAPH_SCHEMA_TEXT` extracts the schema from this template, so the change is reflected in the agent tool as well. This template is also used by Text2Cypher in the default (non-agent) path. To keep the schema in one place, it stays shared, and the default path's system prompt wording "그래프 정보 (지분공시 제출인 관계 …)" (Graph information (ownership-disclosure filer relationships …)) is also changed to "지분·출자·계열 관계" (ownership, investment, and affiliate relationships). The UI uses only the DeepSeek agent, so regression checks are done on the agent path.
- Broaden the `query_ownership_graph` tool description from "지분공시 제출인 관계" (ownership-disclosure filer relationships) to "지분·출자·계열 관계" (ownership, investment, and affiliate relationships).
- Include 2–3 Cypher examples in the tool description: multi-hop investment (`OWNS*1..3`), circular shareholding, and reverse lookup (who holds this company).
- In the agent system prompt (`app/agent/prompts.py`), instruct the agent to use this tool for relationship questions.
- When an answer states an ownership ratio, have it also state `as_of` (reference date) and the source disclosure.

## Measurement

1. **Extraction accuracy** (`eval/kg_gold.yaml`)
   - Ground truth: `OWNS` among watchlist companies (including ownership ratio) and whether they belong to the same business group.
   - How the ground truth is built: the implementer confirms candidates found in the tables (the current 41 string-search results) against the original tables.
   - Metrics: relationship precision and recall, and the share of ownership ratios that match exactly.
   - Additional check: randomly sample 20 non-watchlist rows and compare them against the original.
   - **Wiring criterion:** the graph is connected to the agent only if watchlist relationship precision is at least 95% and ownership ratio match is at least 95%. If the criterion is not met, revise the prompt and re-extract. If it is not met within 3 attempts, stop and report the results.
2. **Question accuracy**
   - Add 8 relationship questions to `eval/dataset.yaml` (`expected_tools: [query_ownership_graph]`). The proposed questions are:
     - 삼성물산이 지분을 가진 워치리스트 기업과 각 지분율은? (Which watchlist companies does Samsung C&T hold stakes in, and at what ratios?)
     - SK하이닉스의 지분을 가진 회사는? (Which companies hold stakes in SK Hynix?)
     - 현대자동차 그룹에 순환출자 고리가 있어? (Is there a circular shareholding loop in the Hyundai Motor group?)
     - 삼성생명이 직접 또는 다른 회사를 거쳐 지분을 가진 상장 계열사는? (Which listed affiliates does Samsung Life hold stakes in, directly or through other companies?)
     - LG전자와 LG에너지솔루션은 같은 기업집단이야? (Are LG Electronics and LG Energy Solution in the same business group?)
     - F&F 계열회사는 몇 개야? (How many affiliates does F&F have?)
     - 삼성전자가 경영참여 목적으로 출자한 회사는 몇 개야? (How many companies has Samsung Electronics invested in for management participation?)
     - 기아의 지분을 가진 워치리스트 기업은? (Which watchlist companies hold stakes in Kia?)
   - Run them with the DeepSeek agent before and after extraction and compare.
3. **Regression check:** after extraction, run the existing 64 questions once with the DeepSeek agent and confirm that the thresholds in "What counts as failure" are not exceeded.
4. Record the results in `docs/rag-quality-history.md`, and update the graph schema and generation process in `docs/guide/rag.md`.

## Left to the implementer

- LLM prompt wording and the details of the JSON output format.
- The token threshold for splitting sections.
- Module location (e.g., `app/services/company_kg.py`) and test structure. Extraction is tested by swapping in fake LLM responses.
- Initial entries of the alias table, starting from the table used to find the 41 connections above.
