# Agent, Tool Calling, and MCP

[한국어 버전](agent.md)

The DeepSeek agent picks the tools a question needs, runs them, and bases its answer on their results. The chat screen always generates answers this way.

## Question Processing Flow

```mermaid
flowchart TD
    q["Question"] --> gin{"Guardrails<br/>question check"}
    gin -->|"Blocked"| block["Return notice message"]
    gin -->|"Passed"| alias["Company aliases to official names<br/>Note corp_code of other companies"]
    alias --> llm["Call DeepSeek<br/>Pass up to 13 tool definitions"]
    llm --> pick{"Is a tool call needed?"}
    pick -->|"Yes"| check{"Executor check<br/>arguments · repeats · limit"}
    check -->|"Passed"| run["Run tool"]
    check -->|"Rejected"| err["Error result"]
    run --> clean["Guardrails<br/>remove instructions from results"]
    clean --> llm
    err --> llm
    pick -->|"No"| ans["Final answer"]
    ans --> gout["Guardrails<br/>answer check"]
    gout --> out["Display answer · sources · tool call log"]
```

- Company aliases in a question ("삼전", "하닉") are replaced with official names using the dictionary in [`app/company_alias.py`](../../app/company_alias.py). If the question mentions a watchlist company other than the current company, the system prompt gives the model that company's `corp_code`. The rules are in the [RAG guide](rag.en.md#matching-company-aliases).
- When a calculation is needed, the model calls `calculate`.
- Built-in tools are defined in [`app/agent/tools.py`](../../app/agent/tools.py), and external MCP tools in [`app/agent/external_mcp.py`](../../app/agent/external_mcp.py).
- [`app/agent/loop.py`](../../app/agent/loop.py) repeats the model calls, and [`app/agent/executor.py`](../../app/agent/executor.py) runs the tools.

## The 13 Tools

| Tool | Data source | Function | Requirements |
| --- | --- | --- | --- |
| `search_disclosures` | Neo4j vector index | Searches disclosure and news chunks. `doc_type=NEWS` searches news only | Ollama `bge-m3` |
| `get_financials` | DART API | Key accounts (revenue, operating profit, net income) | DART API key |
| `list_recent_disclosures` | Neo4j graph | Recent disclosure list (period · type · count) | - |
| `query_ownership_graph` | Neo4j graph | Read-only Cypher (max 200 rows, 10 seconds). Looks up disclosure filers, inter-company equity stakes (`OWNS`), and affiliate group membership (`MEMBER_OF`). Rejects questions about years before the graph's reference date | - |
| `calculate` | - | Four basic arithmetic operations and parentheses | - |
| `web_search` | Tavily | Information not found in disclosures | Tavily API key |
| `dart_largest_shareholder` | External MCP · `opendart-mcp` | Stakes of the largest shareholder and related parties | DART API key |
| `dart_dividend` | External MCP · `opendart-mcp` | Dividend per share, payout ratio, dividend yield | DART API key |
| `dart_executives` | External MCP · `opendart-mcp` | Executive roster | DART API key |
| `dart_financial_index` | External MCP · `opendart-mcp` | Profitability · stability · growth · activity indicators | DART API key |
| `krx_stock_price` | External MCP · `pykrx-mcp` | Daily open · high · low · close · volume (max 31 days) | - |
| `krx_market_cap` | External MCP · `pykrx-mcp` | Daily market capitalization · listed shares (max 31 days) | KRX account |
| `krx_market_fundamentals` | External MCP · `pykrx-mcp` | Daily PER · PBR · EPS · BPS (max 31 days) | KRX account |

If the company is not on the watchlist, the result is empty, or an external API error occurs, the tool returns `ok=false`. The model can then use another tool or answer from the evidence it already has.

## Tool Call Checks

```mermaid
flowchart LR
    call["Tool call"] --> s{"Do the arguments match the schema?"}
    s -->|"No"| e1["Return argument error"]
    s -->|"Yes"| r{"Already called with<br/>the same tool and arguments?"}
    r -->|"Yes"| e2["Reject repeated call"]
    r -->|"No"| l{"Reached the limit of 6 calls per question?"}
    l -->|"Yes"| e3["Reject call<br/>Ask for an answer from evidence so far"]
    l -->|"No"| ok["Run"]
```

When the executor rejects a call, it also returns the reason to the model. The model uses that reason to decide what to do next.

## External MCP Tools

The app's **MCP client** picks only the tools it needs from external MCP servers and connects them to the agent.

```mermaid
sequenceDiagram
    participant E as Tool executor
    participant P as MCP client<br/>(mcp_pool.py)
    participant S as opendart-mcp<br/>(launched with uvx)
    participant D as OpenDART API

    E->>P: dart_dividend(year=2025)
    Note over P: Add company code<br/>Convert report code
    alt First call to this server for the current question
        P->>S: Start server (uvx, about 0.3–0.6 s)
    end
    P->>S: tools/call get_dividend_info
    S->>D: Dividend lookup
    D-->>S: Result
    S-->>P: JSON
    Note over P: Check status for errors<br/>Summarize result as a table and mask keys
    P-->>E: Result and source (DART_API, receipt number)
```

| Rule | Details |
| --- | --- |
| Connection scope | Connects 4 of the 83 tools in `opendart-mcp`, and 3 tools from `pykrx-mcp`. The full set of tool descriptions runs to more than 40,000 characters |
| Company scope | The executor fills in the company code and stock code of the company selected in the chat |
| Runtime environment | The external servers use MCP SDK 1.x. They start in a separate environment with `uvx --with "mcp<2"` |
| Lifetime | A server starts on its first call and shuts down when the question has been processed |
| Failure handling | If a server fails to start or does not respond within 30 seconds, that call fails. The agent continues answering |
| Credentials | The DART key is passed to `opendart-mcp`, and the KRX account to `pykrx-mcp`. Server `stderr`, which contains secrets, is excluded from logs |
| Result size | Row lists are converted into a table made of `columns` and `rows` that fits within 4,000 characters |

The first run can exceed 30 seconds while packages download. You can fetch them in advance with the commands below.

```bash
uvx --with "mcp<2" opendart-mcp@0.1.0 --help
uvx --with "mcp<2" pykrx-mcp@0.1.3 --help
```

Other MCP clients can use this project's own tools through its MCP server. [`app/agent/mcp_server.py`](../../app/agent/mcp_server.py)

## Requests and Responses

Example calls to the DeepSeek agent are in [Chat requests and sources](reference.en.md#chat-requests-and-sources).

| Response field | Details |
| --- | --- |
| `answer` | Final answer. A Guardrails notice may be appended at the end |
| `sources` | Sources. A `docType` of `DART_API` · `KRX` · `WEB` marks an external tool result |
| `toolCalls` | In call order: `name`, `arguments`, `ok`, `summary` (first 200 characters of the result) |

| Situation | Response |
| --- | --- |
| `corpCode` is empty | HTTP 400 |
| Agent run failed (model error, timeout) | HTTP 502, `"에이전트 실행 실패"` |
| `history` is present | Follow-up questions are rewritten as standalone questions before being passed to the agent |
| Number of search results | The model sets it as an argument to the search tool |

The request's progress stages are available from `/chat/stream`. [Streaming responses](reference.en.md#streaming-responses)

## Agent Evaluation

In evaluation, `--agent` turns on the agent, and `--external-mcp` adds the external MCP tools. [Running and comparing evaluations](evaluation.en.md#running-and-comparing-evaluations)

| Agent evaluation metric | Meaning |
| --- | --- |
| `tool_selection` | Share of items where at least one expected tool was called |
| `unnecessary_web` | Share of items where a web search was called when it was not in the expected tool list |
| `tool_errors` | Failed tool calls per item |
| `tool_calls` | Tool calls per item |

- Retrieval metrics (`hit_*`) are calculated from the chunks returned by `search_disclosures`.
- All tool results are used as evidence when grading answers.
- The full set of metrics is in [Answer evaluation](evaluation.en.md).

## References

- [Model Context Protocol specification](https://modelcontextprotocol.io/specification/latest) · The standard for the MCP client and server implementations
- [opendart-mcp](https://pypi.org/project/opendart-mcp/) · [pykrx-mcp](https://pypi.org/project/pykrx-mcp/) · The external MCP servers connected to the app
- [DeepSeek API docs: Tool Calls](https://api-docs.deepseek.com/guides/tool_calls) · The standard for tool definition and call formats
- [uv: Tools (uvx)](https://docs.astral.sh/uv/concepts/tools/) · How the external MCP servers are launched separately from this repository
- [Open DART API guide](https://opendart.fss.or.kr/guide/main.do) · APIs for disclosure search, original document files, and financial data
- [pykrx](https://github.com/sharebook-kr/pykrx) · The KRX market data library that pykrx-mcp wraps
- [Tavily docs](https://docs.tavily.com/) · The search API used by the `web_search` tool
