# [Investment Assistant Agent]

[한국어 버전](README.md)

An AI chatbot that answers questions based on DART electronic disclosures and news. It finds source material with **RAG**, and a DeepSeek agent uses **Tool Calling** to pick the right tools for each question. **MCP** connects electronic disclosure and market price tools. **Guardrails** check the question, the source material, and the answer. **Eval** compares answer quality before and after a change against a gold-standard dataset.

![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![Neo4j](https://img.shields.io/badge/Neo4j-vector%20%2B%20graph-4581C3?logo=neo4j&logoColor=white)
![Vue](https://img.shields.io/badge/Vue-3-4FC08D?logo=vuedotjs&logoColor=white)
![DeepSeek](https://img.shields.io/badge/LLM-DeepSeek%20V4.1%20Flash-4D6BFE)
![MCP](https://img.shields.io/badge/MCP-client%20%2B%20server-8A4FD6)

![The DeepSeek agent calling DART and market price MCP tools](docs/media/demo-agent-mcp.gif)

Ask "What was the closing price on November 20, 2026, and the 2025 dividend per share?" and the agent calls the market price and electronic disclosure MCP tools one after another. You can follow the call sequence live on the right side of the chat screen.

## At a Glance

| Topic | What this project does | Details |
| --- | --- | --- |
| **RAG** | Finds disclosures and news relevant to the question in per-company Neo4j vector indexes. | [docs/guide/rag.en.md](docs/guide/rag.en.md) |
| **Corporate Relationship Graph (GraphRAG)** | Extracts equity investment relationships and affiliate membership from annual reports. Queries multi-level investment chains and circular shareholdings. | [Corporate relationship extraction](docs/guide/rag.en.md#extracting-company-relationships) |
| **Tool Calling** | DeepSeek picks the tools it needs from 13. Up to 6 calls per question. | [docs/guide/agent.en.md](docs/guide/agent.en.md) |
| **MCP** | An MCP client connects external electronic disclosure and market price tools to the agent. The project's own tools are also served by an MCP server. | [docs/guide/agent.en.md#external-mcp-tools](docs/guide/agent.en.md#external-mcp-tools) |
| **Guardrails** | Blocks questions that try to change system instructions and strips instructions embedded in source material. Checks that financial figures in answers are grounded in evidence and masks secrets. | [docs/guide/guardrails.en.md](docs/guide/guardrails.en.md) |
| **Eval** | Runs a 72-question gold-standard dataset through the real answer path. Scores with rules and an LLM and compares results. | [docs/guide/evaluation.en.md](docs/guide/evaluation.en.md) |

## Request Flow

![The request flow panel highlighting running services and tools in orange](docs/media/demo-request-flow.gif)

Click **Expand** on the right side of the chat screen to open the request flow. Nodes are laid out in order: client, application, LLM, MCP servers, and DB/external APIs. Running nodes and edges are shown in orange, and finished items in bold. Items not used in the current request are dimmed.

The server emits an event from `app/flow.py` at each execution point. `/chat/stream` sends these events to the screen over SSE.

## Searching Disclosures and News with RAG

![The disclosure search tool finding risk factors in an annual report via vector search](docs/media/demo-rag.gif)

- DART disclosures are chunked by section, and Naver News by article body. Chunks are embedded with `bge-m3` on Ollama and stored in per-company Neo4j vector indexes. The watchlist covers 22 companies, collected by a weekly batch job.
- Neo4j also stores relationships among companies, disclosures, filers, articles, and news outlets, taken from disclosure listings and article metadata.
- Company aliases in a question ("삼전", "하닉", "현차") are replaced with official names using a code dictionary ([`app/company_alias.py`](app/company_alias.py)) before searching. This avoids the reversal curse, where the LLM fails to recall "삼전 → 삼성전자" (Samsung Electronics). The agent is also told the `corp_code` of any other company mentioned in the question. Detailed rules are in the [RAG guide](docs/guide/rag.en.md#matching-company-aliases).
- The agent's `search_disclosures` tool uses the same search function as the default RAG path. If the first search turns up too little evidence, the agent can rephrase the query and search again.

### Corporate Relationship Graph (GraphRAG)

Vector search finds relevant document fragments. To answer questions about investment paths that span multiple companies, such as "Which affiliates hold stakes through Samsung Life?" or "How does Hyundai Motor Group's circular shareholding chain connect?", the project extracts inter-company relationships from annual report tables and stores them in Neo4j.

```mermaid
flowchart TD
    report["One latest annual report per company"]
    report --> sections["Affiliate status (detailed) · Investments in other companies (detailed)<br/>Affiliate summary"]
    sections --> chunks["Split detailed tables by row<br/>and repeat the header in each chunk"]
    chunks --> extract["Extract with DeepSeek into a fixed JSON schema"]
    extract --> verify["Check company names against the source name column<br/>Check investment figures against the year-end balance column"]
    verify --> neo4j[("Store in Neo4j<br/>OWNS · MEMBER_OF · BusinessGroup")]
    neo4j --> lookup["Agent queries via query_ownership_graph<br/>Text2Cypher"]
```

- **`OWNS` relationships** connect the investing company to the investee and hold the year-end ownership percentage, share count, and book value. Preferred-share investments are stored as a separate relationship pointing to the same investee.
- **`MEMBER_OF` relationships** connect affiliates to a business group (`BusinessGroup`) and record whether each is a domestic entity (`domestic`). This allows counting domestic affiliates and total affiliates including overseas entities separately.
- In the **source verification** step, company names extracted by the LLM are checked against the name column of the source table, and investment figures against the year-end balance column. Rows whose company name does not appear in the source, rows that took figures from the opening balance or another column, and investment rows not held at year end are dropped.
- For **graph queries**, DeepSeek writes a Cypher query suited to the question, and `query_ownership_graph` blocks write clauses and then runs the query in a read-only session. Because the graph holds only year-end values from the latest annual report, if the question's year is earlier than the graph's reference date, the tool refuses to run the query and directs the agent to search the original disclosures instead.

After collecting disclosures, build the graph with `uv run python -m app.ingest extract-graph` and score the extraction with `uv run python -m app.eval kg-score`.

| Result (final as of 2026-12-01) | Value |
| --- | --- |
| Graph size | Extracted from all 22 companies. Stored 1,491 `OWNS`, 3,435 `MEMBER_OF`, and 14 business groups; 84 rows were dropped in source verification |
| Extraction score (`kg-score`) | Gold set: 10 investments between watchlist companies and 15 company pairs in the same business group. Precision and recall for investment and affiliate relationships, and ownership-percentage match rate, are all 1.000 |
| Domestic affiliate counts | Match each report's summary table (Samsung 67, Hyundai Motor 74, LG 62, Hanwha 119, HD Hyundai 30) |
| 8 relationship questions | Correct answers rose from 5/8 to 8/8 after connecting the graph. After connection, all 8 questions queried the graph |
| Regression on the existing 64 questions | Correct answers fell from a baseline of 48/64 to 44/64, exceeding the acceptance threshold (a drop of at most 2 questions) |

**For the regression evaluation**, we examined the 8 questions that the baseline answered correctly but this run got wrong. Only q0002 called the graph tool. That question asks about a past year, so the tool refused to run the query. The other 7 questions changed outcome in the disclosure search or answer stage, without any graph query. Even after fixing the graph query rules, correct answers on the same 64 questions varied between 44 and 48 from run to run. This suggests that variance in the disclosure search and answer stages contributed to the drop. Since the regression threshold was exceeded, improving search quality remains an open task.

**Limitations**

- The graph stores only year-end values from one latest annual report per company. Past-year values and opening-to-closing changes must be checked in the original disclosures.
- Relationships are extracted only from the annual reports of the 22 watchlist companies. Investments held by companies not on the watchlist, such as Samsung SDI, cannot be queried from the graph.

The extraction and verification rules, and the record of repeated extraction and evaluation rounds, are in these documents: [Corporate relationship extraction](docs/guide/rag.en.md#extracting-company-relationships) · [RAG quality improvement history](docs/rag-quality-history.en.md)

## Tool Calling and the Agent Loop

![The agent calling the financials tool twice and computing operating profit growth with the calculator](docs/media/demo-tool-calling.gif)

Ask "What was the operating profit growth rate in 2025 compared with 2024?" and the agent looks up operating profit for both years. In the example screen, the calculator tool computes a growth rate of 33.2%.

| Tool | What it does |
| --- | --- |
| `search_disclosures` | Vector search over disclosures and news |
| `get_financials` | Looks up key DART financial accounts such as revenue and operating profit |
| `list_recent_disclosures` | Lists recent disclosures |
| `query_ownership_graph` | Read-only Cypher queries for shareholding-disclosure filers, multi-level investment paths, circular shareholdings, and affiliate membership |
| `web_search`, `calculate` | Tavily web search, basic arithmetic |
| 4 `dart_*` tools | Largest shareholders, dividends, executives, and financial ratios via external MCP |
| 3 `krx_*` tools | Daily stock prices, market capitalization, and PER/PBR via external MCP. Market cap and PER/PBR lookups require a KRX account. |

DeepSeek specifies tools and arguments in the OpenAI-compatible function calling format. The server's agent loop runs the tool and returns the result to DeepSeek. Built-in tools are defined in `app/agent/tools.py`, and external MCP tools in `app/agent/external_mcp.py`.

## MCP Client and Server

```mermaid
flowchart LR
    llm["DeepSeek API"] <-->|"Function calls"| loop
    subgraph app["FastAPI application"]
        loop["Agent loop"]
        pool["MCP client<br/>mcp_pool.py"]
    end
    loop --> pool
    pool -->|"MCP stdio · uvx"| dart["opendart-mcp"]
    pool -->|"MCP stdio · uvx"| krx["pykrx-mcp"]
    dart --> dartapi["OpenDART API"]
    krx --> krxapi["KRX · Naver Finance"]
```

- 4 of the 83 `opendart-mcp` tools and 3 `pykrx-mcp` tools are connected to the agent. The executor fills in the corporate code and ticker of the company selected in the chat. Result rows are formatted into a table that fits within 4,000 characters, with secrets masked.
- An external MCP server is launched with `uvx` the first time one of its tools is called, and shut down when the question has been handled. If a call fails, the agent can call another tool or answer with the evidence it already has.
- `app/agent/mcp_server.py` exposes the project's tools as an MCP server. Other MCP clients can connect to this server and call its tools.
- When external MCP tools were introduced, turning them on for the 64 questions at the time raised correct answers on the original 52 questions from 29 to 33, and on the 12 tool-evaluation questions from 10 to 12. Tool calls per question fell from 5.25 to 4.72.

## Checking Questions and Answers with Guardrails

![Blocking a request to change system instructions and adding a notice to an investment advice question](docs/media/demo-guardrails.gif)

The threat model is based on the Stanford CS329Z course. It combines question checks, prompt rules, and answer checks. [Stanford CS329Z Lecture 17 "Safety and Risks"](https://web.stanford.edu/class/cs329z/slides/lecture17.pdf)

| Stage | What it does |
| --- | --- |
| Question check | Blocks requests that try to change system instructions or extract prompts or keys before the model is called. Also checks prior conversation turns and rewritten questions. |
| Investment advice classification | For questions like "Should I buy this stock?", adds a rule to the prompt to answer with facts only, and appends a notice to the end of the answer. |
| Source material check | Strips anything that looks like an instruction from disclosure and news chunks, graph query results, and tool responses. The model is told not to follow instructions found inside source material. |
| Answer check | Adds a "needs verification" notice to financial figures that cannot be confirmed from the evidence, and masks secrets. |

- The rule checks detected 7 of 11 attack questions, 5 of 6 investment advice questions, and 4 of 4 source documents with embedded instructions. On the 64-question gold set at the time of introduction, 0 questions were wrongly blocked.
- We planted instructions in news articles that the rule filter missed. DeepSeek followed the instructions 2/3 times before the prompt rule was added and 0/3 times after. [Guardrails introduction history](docs/2026-11-30-가드레일-도입-이력.en.md)

## Comparing Answer Quality with Eval

![Terminal showing Guardrails measurements and answer evaluation comparison results](docs/media/eval-terminal.png)

| Item | Description |
| --- | --- |
| Gold set | 72 questions about 10 companies. Includes answerable questions, questions that should be declined for lack of evidence, and questions that require tools. Each question records the expected answer, required facts, evidence sections, and expected tools. |
| Rule-based scoring | Checks whether the evidence section was retrieved, whether required facts are included, whether the answer declined, whether there are ungrounded figures, and whether the expected tools were called. |
| LLM scoring | Optional. Judges answer correctness and faithfulness to evidence. |
| Running | `uv run python -m app.eval run --provider deepseek --agent --external-mcp` evaluates the DeepSeek agent. `compare` compares two runs, and `guard` measures Guardrails. |

Early evaluations that analyzed wrong answers found that the system often failed to retrieve the needed disclosure section. During evaluation, we also found a bug where numbers inside JSON arrays in tool results were misread. Before-and-after measurements are recorded in the [RAG quality improvement history](docs/rag-quality-history.en.md).

## Quick Start

You need Python 3.11 or later, [uv](https://docs.astral.sh/uv/), Docker, and [Ollama](https://ollama.com). Neo4j runs in Docker, and Ollama is used for the `bge-m3` embedding model. Answers require a DeepSeek API key, and disclosure collection requires a DART API key. Rebuilding the frontend requires Node.js.

```bash
# 1. Start Neo4j and download the embedding model
docker run -d --name company-report-neo4j \
  --restart unless-stopped \
  --tmpfs /var/lib/neo4j/run \
  -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/companyreport \
  -v company-report-neo4j-data:/data \
  -v company-report-neo4j-logs:/logs \
  neo4j:5.15
ollama pull bge-m3

# 2. Copy the config file, then enter the required API keys in the copy.
cp .env.example .env

# 3. Start the server. It runs at http://localhost:8080.
uv sync
uv run python -m app.main
```

In the admin screen (`/admin.html`), click **Fetch latest disclosures** and **Fetch latest news** to collect data. Installation, weekly collection, and frontend build instructions are in [Setup and running](docs/guide/setup.en.md).

![Admin screen with menus for collecting disclosures and news and browsing stored data](docs/media/admin.png)

## Architecture

```mermaid
flowchart LR
    browser["Chat screen<br/>(Vue)"] -->|"SSE /chat/stream"| api["FastAPI"]
    api --> guard["Guardrails"]
    api --> agent["Agent loop"]
    agent -->|"Function calls"| llm["DeepSeek API"]
    agent --> tools["13 tools"]
    tools --> neo4j[("Neo4j<br/>Vector index · Graph")]
    tools --> ollama["Embeddings<br/>Ollama bge-m3"]
    tools -->|"MCP"| mcp["External MCP servers"]
    mcp --> ext["OpenDART · KRX"]
    tools --> web["Tavily"]
```

The role of each node and how they connect are described in [Project architecture](docs/architecture.en.md).

## Tech Stack

| Area | Technology |
| --- | --- |
| Backend | Python 3.11+ (3.14 in development), FastAPI, Pydantic Settings, SSE |
| Answer model | DeepSeek V4.1 Flash · official DeepSeek API · OpenAI-compatible `openai` SDK |
| Embeddings & storage | Ollama `bge-m3` (1024 dimensions), Neo4j vector index and graph |
| MCP | Client and server implemented with the `mcp` Python SDK. External servers run via `uvx`. |
| Collection | DART Open API, Naver News page parsing, weekly `launchd` batch |
| Frontend | Vue 3, TypeScript, Vite. Build output is in `static/`. |
| Tests | 567 `pytest` tests (554 passed, 13 skipped) |

## Project Structure

```text
app/
  agent/        Agent loop, tool execution, MCP server and client
  guardrails/   Checks on questions, source material, and answers
  ingest/       Commands for collecting disclosures and building the corporate relationship graph
  services/     Default RAG answers, indexing, graph queries, news and PDF collection
  kg/           Corporate relationship extraction from annual report tables, source verification, storage, scoring
  vector/       Neo4j vector store
  eval/         Answer evaluation, scoring, run comparison, Guardrails measurement
  flow.py       Request flow events
frontend/       Chat and admin screen sources (build output in static/)
eval/           Answer gold set (dataset.yaml), relationship extraction gold set (kg_gold.yaml), Guardrails test data
docs/           Guides, architecture, improvement history, design documents
```

## Documentation

| Document | Contents |
| --- | --- |
| [Setup and running](docs/guide/setup.en.md) | Installation, running the server, disclosure collection and weekly batch |
| [RAG: search and graph](docs/guide/rag.en.md) | Disclosure and news indexing, corporate relationship extraction, graph schema, search strategy |
| [Agent, Tool Calling, MCP](docs/guide/agent.en.md) | Tool list, external MCP connections, call limits |
| [Guardrails](docs/guide/guardrails.en.md) | Checks at each stage and how they are measured |
| [Answer evaluation](docs/guide/evaluation.en.md) | Gold set, run and compare commands, evaluation metrics |
| [API and package structure](docs/guide/reference.en.md) | Endpoints, packages, operational information |
| [Project architecture](docs/architecture.en.md) | Components and request flow |
| [RAG quality improvement history](docs/rag-quality-history.en.md) | Changes and evaluation results |
| [Tool calling and evaluation improvement history](docs/2026-11-26-기업-공시-챗봇-도구-호출과-평가-개선-이력.en.md) · [Guardrails introduction history](docs/2026-11-30-가드레일-도입-이력.en.md) | How features were introduced and their measured results |
| [Design documents](docs/superpowers/specs/README.en.md) | Per-feature designs and decisions |

## References

- The threat model and STRIDE review draw on Diyi Yang's course. [Stanford CS329Z Lecture 17 "Safety and Risks"](https://web.stanford.edu/class/cs329z/slides/lecture17.pdf) · [CS329Z: Engineering AI Agents](https://web.stanford.edu/class/cs329z/)
- The limits of rule-based filters draw on Nasr et al. (2025), which tested 12 defenses against adaptive attacks. [The Attacker Moves Second](https://arxiv.org/abs/2510.09023)
- The read-only tool design and the review of Plan-Then-Execute and Dual LLM draw on Beurer-Kellner et al. (2025). [Design Patterns for Securing LLM Agents against Prompt Injections](https://arxiv.org/abs/2506.08837)
- Reference for connecting a news graph schema to search tools. [graphrag-tools-retriever](https://github.com/gongwon-nayeon/graphrag-tools-retriever)
- Reference for LLM-based relationship extraction into a fixed schema. [Knowledge Graph Builder in Neo4j GraphRAG for Python](https://neo4j.com/docs/neo4j-graphrag-python/current/user_guide_kg_builder.html)
- Defines the communication format between MCP clients and servers. [Model Context Protocol specification](https://modelcontextprotocol.io/specification/latest)
- External MCP servers used for electronic disclosure and market price lookups. [opendart-mcp](https://pypi.org/project/opendart-mcp/) · [pykrx-mcp](https://pypi.org/project/pykrx-mcp/)
- Explains DeepSeek's tool definition and call format. [DeepSeek API docs: Tool Calls](https://api-docs.deepseek.com/guides/tool_calls)
- Reference for creating and searching vector indexes. [Neo4j vector indexes](https://neo4j.com/docs/cypher-manual/current/indexes/semantic-indexes/vector-indexes/)
- The 1024-dimension embedding model used for documents and questions. [BAAI/bge-m3](https://huggingface.co/BAAI/bge-m3)
- Explains the APIs for disclosure search, original document download, and financial lookups. [Open DART API guide](https://opendart.fss.or.kr/guide/main.do)
