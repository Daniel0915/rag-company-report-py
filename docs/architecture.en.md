# Project Structure

[한국어 버전](architecture.md)

This document uses diagrams to show the components of the corporate disclosure chatbot and what they exchange with one another. Arrows show the direction of calls. Dashed lines show flows triggered by batch jobs or manual runs rather than by every request. Current as of 2026-11-27.

## Overview

A single FastAPI server handles the UI, the REST API, answer generation, and ingestion. All data lives in one place: Neo4j. Vector search chunks and the company, disclosure, and news graph are stored in the same database.

```mermaid
flowchart LR
    user(["User browser<br/>static/index.html · admin.html"])

    subgraph server["FastAPI server (app/main.py)"]
        routers["Routers<br/>app/routers/*"]
        chat["Fixed RAG path<br/>CompanyChatService"]
        agent["Agent path<br/>AgentService"]
        tools["6 tools<br/>app/agent/tools.py"]
        ingest["Ingestion and indexing<br/>IngestRunner · NewsIngestService<br/>AdminDocumentService"]
    end

    subgraph local["Running on this machine"]
        neo4j[("Neo4j (Docker)<br/>vector index + graph")]
        ollama["Ollama<br/>qwen2.5:3b answers<br/>bge-m3 embeddings"]
        cli["claude CLI<br/>(subscription login)"]
        mcp["MCP server (stdio)<br/>app/agent/mcp_server.py"]
        extmcp["External MCP servers (uvx)<br/>opendart-mcp · pykrx-mcp"]
    end

    subgraph external["External services (internet)"]
        dart["OpenDART API"]
        naver["Naver News<br/>(search and article page scraping)"]
        tavily["Tavily web search API"]
        openrouter["DeepSeek API<br/>deepseek-flash (V4.1 Flash)"]
        krx["KRX · Naver Finance<br/>(pykrx)"]
        anthropic["Claude (Anthropic)<br/>subscription account"]
    end

    user -->|"HTTP /api/..."| routers
    routers -->|"agent=false"| chat
    routers -->|"agent=true"| agent
    routers -.->|"indexing · news · PDF upload"| ingest

    chat -->|"vector search · Cypher"| neo4j
    chat -->|"question embedding · local answers"| ollama
    chat -->|"deepseek answers"| openrouter
    chat -->|"claude answers"| cli

    agent -->|"Function Calling<br/>(local)"| ollama
    agent -->|"Function Calling<br/>(deepseek)"| openrouter
    agent -->|"claude -p --mcp-config"| cli
    agent -->|"direct call"| tools
    cli -->|"MCP (stdio)"| mcp
    mcp -->|"direct call"| tools
    cli --> anthropic

    tools --> neo4j
    tools --> ollama
    tools --> dart
    tools --> tavily
    tools -->|"MCP stdio<br/>(5 external tools)"| extmcp
    extmcp --> dart
    extmcp --> krx

    ingest -.-> dart
    ingest -.-> naver
    ingest -.->|"embeddings"| ollama
    ingest -.->|"store chunks and nodes"| neo4j
```

## Two Paths for Producing Answers

The chat request's `agent` value selects the path. The `provider` value (`local`, `deepseek`, or `claude`) selects which model writes the answer.

### Fixed RAG Path (`agent=false`)

The order of steps is fixed in code. The model receives the search results and only writes the answer.

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant R as /api/company-report/chat
    participant S as CompanyChatService
    participant O as Ollama (bge-m3)
    participant N as Neo4j
    participant L as Answer model<br/>(Ollama · DeepSeek API · claude CLI)

    B->>R: question, corpCode, provider, agent=false
    R->>S: chat()
    opt When there is conversation history
        S->>L: Rewrite the question (rewrite_query)
    end
    S->>O: Embed the question
    S->>N: Vector search (per-company index, top-k)
    S->>L: Text2Cypher (generate a graph query)
    S->>N: Run Cypher (read-only)
    alt When there is no Cypher, it fails, or the result is empty
        S->>N: Expand the graph from the disclosures of the retrieved chunks (VectorCypher)
    end
    S->>L: System prompt (chunks + graph) + question
    L-->>S: Answer
    S-->>B: answer, sources
```

### Agent Path (`agent=true`)

The model chooses which tools to call, reviews the results, and then either calls more tools or answers. Each question allows at most 6 tool calls (`agent_max_tool_calls`). Tool definitions live in one place, `app/agent/tools.py`. Only the way the tools are connected differs between providers.

```mermaid
flowchart TB
    q["Question + corpCode"] --> svc["AgentService"]

    svc -->|"local · deepseek"| loop["Loop inside our server<br/>app/agent/loop.py"]
    loop <-->|"Function Calling<br/>tools definitions ↔ tool_calls"| model1["Ollama (qwen2.5:3b)<br/>or DeepSeek API"]
    loop -->|"run tool_calls"| exec["ToolExecutor<br/>call limit · logging"]

    svc -->|"claude"| cliproc["claude -p<br/>--strict-mcp-config<br/>--allowedTools mcp__... (6)"]
    cliproc <-->|"The loop runs inside the CLI"| model2["Claude (subscription)"]
    cliproc -->|"MCP stdio<br/>tools/list · tools/call"| mcpsrv["mcp_server.py<br/>(child process per request)"]
    mcpsrv --> exec2["ToolExecutor<br/>JSON Lines trace file"]

    exec --> T
    exec2 --> T

    subgraph T["6 tools (tools.py)"]
        t1["search_disclosures<br/>→ Neo4j vector search + Ollama embeddings"]
        t2["list_recent_disclosures<br/>→ Neo4j graph"]
        t3["query_ownership_graph<br/>→ Neo4j Cypher (read-only)"]
        t4["get_financials<br/>→ OpenDART API"]
        t5["web_search<br/>→ Tavily API"]
        t6["calculate<br/>→ local computation"]
    end

    subgraph X["External MCP tools (external_mcp.py)"]
        x1["dart_largest_shareholder · dart_dividend<br/>dart_executives · dart_financial_index"]
        x2["krx_stock_price"]
        x3["KRX login tools<br/>krx_market_cap · krx_market_fundamentals"]
    end
    exec --> X
    exec2 --> X
    X -->|"MCP stdio · started per request<br/>mcp_pool.py"| ext["uvx opendart-mcp 0.1.0<br/>uvx pykrx-mcp 0.1.3"]
    ext --> extapi["OpenDART API · KRX/Naver Finance"]
```

Function Calling and MCP differ in which link of the chain they connect.

- **Function Calling connects the model and the app.** The model responds with "please call this tool with these arguments," and the app runs it. For `local` and `deepseek`, our server plays the app role, so it calls the tool functions directly.
- **MCP connects the app and a tool server.** On the `claude` path, the `claude` CLI plays the app role. The CLI cannot call our Python functions directly, so we wrap the same tools in an MCP server and attach it to the CLI. The link between the CLI and the Claude model is still Function Calling.
- **For external MCP tools, our app is the MCP client.** When external MCP tools are enabled, `mcp_pool.py` starts `opendart-mcp` and `pykrx-mcp` and sends `tools/call`. With `local` and `deepseek`, our server calls them directly. With `claude`, our MCP server acts as both server and client and relays calls to the external servers.

## How the Request Flow Panel Is Drawn

The chat UI sends the question to `/chat/stream`, and while the server builds the answer, it streams a flow event for each step. Events are emitted by `step()` in `app/flow.py` at the actual execution points and collected by a per-request collector (`ContextVar`). For the existing `/chat` endpoint and for evaluation, the collector is off, so `step()` does nothing.

```mermaid
sequenceDiagram
    participant B as Chat UI (FlowPanel.vue)
    participant R as /chat/stream
    participant W as Worker thread
    participant S as Services · tools · MCP pool

    B->>R: Question (fetch, body read as a stream)
    R->>W: Run with the collector enabled via copy_context()
    W->>S: chat_service.chat / agent_service.chat
    S-->>W: flow.step(): start / end / error
    W-->>R: Put the event on the queue
    R-->>B: event: flow (light up node)
    S-->>W: Answer
    R-->>B: event: answer
```

- **Default path:** Events come from the service, then question rewriting, embedding (`neo4j_store`), vector search, Text2Cypher, Cypher or VectorCypher, and answer generation, in that order.
- **Agent path:** Events come from model calls (`loop.py`), tool execution (`ToolExecutor`), substeps inside tools (vector search, DART, Tavily, Cypher), and from starting external MCP servers and sending `tools/call` (`mcp_pool.py`). A substep's source node is the step that is currently open.
- **Claude path:** The tools run inside our MCP server, which the CLI starts. That server writes start and end lines to a trace file. The CLI wrapper tails the file every 0.2 seconds and turns those lines into events (`_TraceEvents` in `claude_agent.py`).
- **UI:** Node coordinates and regions are defined in `frontend/src/flowGraph.ts`, and the rules that turn events into node and edge states are in `frontend/src/flowStore.ts`. Edges from an MCP server to outside APIs are invisible to our code, so they are colored from fixed knowledge.

## How Data Comes In

Ingestion has three paths. Each splits text into chunks, embeds them with Ollama `bge-m3`, and stores them in a per-company Neo4j vector index (`company-report-index-{corp_code}`).

```mermaid
flowchart LR
    launchd["Weekly launchd run<br/>scripts/launchd"] -.-> runner["python -m app.ingest<br/>IngestRunner"]
    adminui["Admin UI"] -.->|"POST /api/company-report/index"| runner
    adminui -.->|"POST /api/admin/news/fetch"| news["NewsIngestService"]
    adminui -.->|"POST /api/admin/documents"| pdf["AdminDocumentService"]

    runner -->|"disclosure list · document.xml"| dart["OpenDART API"]
    runner --> xml["xml_reader → splitter<br/>section-level chunks"]
    news -->|"search results · article body"| naver["Naver News"]
    pdf --> pdfsplit["PDF text → chunks"]

    xml --> embed["Ollama bge-m3 embeddings"]
    news --> embed
    pdfsplit --> embed
    embed --> vec[("Neo4j vector index<br/>per-company chunk nodes")]

    runner -->|"Company · Report · Filer nodes"| gdb[("Neo4j graph")]
    news -->|"Article · Media nodes"| gdb
    runner --> ledger["data/company-report-index.json<br/>data/ingest-state.json"]
    runner -.->|"result notification"| notify["macOS Notification Center"]
```

## Neo4j Graph Model

Text2Cypher and the `query_ownership_graph` tool build their Cypher queries on this schema. Write clauses such as `CREATE`, `MERGE`, and `DELETE` are blocked before execution.

```mermaid
graph LR
    Filer["Filer<br/>name"] -->|DISCLOSED| Report["Report<br/>rcept_no · report_nm<br/>rcept_dt · pblntf_ty"]
    Report -->|FILED_BY| Company["Company<br/>corp_code · name · stock_code"]
    Media["Media<br/>name"] -->|PUBLISHED| Article["Article<br/>url · title · published_date"]
    Article -->|ABOUT| Company
    Company -->|"OWNS<br/>ratio · shares · book_value<br/>share_class · as_of · rcept_no"| Company2["Company<br/>name_key only outside the watchlist"]
    Company -->|"MEMBER_OF<br/>listed · domestic<br/>as_of · rcept_nos"| Group["BusinessGroup<br/>name · name_key"]
```

The `extract-graph` command runs separately from disclosure ingestion and extracts `OWNS` and `MEMBER_OF` relationships from tables in annual business reports. [Extracting company relationships](guide/rag.en.md#extracting-company-relationships)

## Evaluation Pipeline

`python -m app.eval run` runs both paths against the reference dataset and scores the results. The judge model is the `claude` CLI (Opus by default), so it incurs no API charges.

```mermaid
flowchart LR
    ds["eval/dataset.yaml<br/>72 questions"] --> run["app.eval.runner"]
    run -->|"no agent"| chat["CompanyChatService<br/>retrieve → answer"]
    run -->|"--agent"| ag["AgentService"]
    chat --> rule["Rule-based scoring (metrics.py)<br/>retrieval hit · fact inclusion<br/>refusal · unsupported numbers"]
    ag --> rule
    rule --> judge["Claude scoring (judge.py)<br/>correctness · groundedness<br/>claude CLI"]
    judge --> out["eval/runs/*.json<br/>per-question results + tokens and cost"]
    out --> cmp["app.eval compare<br/>comparison across runs"]
```

## Folders and Roles

| Folder | Role |
| --- | --- |
| `app/routers` | REST API entry points: chat, indexing, news, graph, admin documents |
| `app/services` | Fixed RAG answers, indexing, graph queries, news and PDF ingestion |
| `app/guardrails` | Guardrails: question checks, investment-advice classification, cleanup of instructions inside external content, answer checks (unsupported numbers, keys) |
| `app/agent` | Agent loop, 6 tools, external MCP tool adapters and session pool, executor, MCP server, Claude CLI integration |
| `app/llm` | Model clients: Ollama, `claude` CLI, OpenAI-compatible (DeepSeek API), usage logging |
| `app/vector` | Neo4j vector store, per-company index management, chunk splitting |
| `app/dart` | OpenDART API client and disclosure XML parser |
| `app/naver` | Naver News search and article scraper (no API key) |
| `app/ingest` | Weekly ingestion runner, state file, locking, notifications |
| `app/eval` | Reference dataset, runs, rule-based scoring, Claude scoring, comparison |
| `frontend` | Source for the chat and admin UIs (Vue 3 + Vite). `npm run build` generates `static/` |
| `static` | Built chat and admin UIs |

## Services Used

- **External APIs:** OpenDART, DeepSeek API (deepseek-flash), Tavily web search
- **External MCP servers:** opendart-mcp, pykrx-mcp (KRX and Naver Finance market data)
- **Claude:** Logged-in `claude` CLI (subscription)
- **Scraping:** Naver News
- **Local:** Neo4j (Docker), Ollama
