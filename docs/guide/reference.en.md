# API and Package Structure

[한국어 버전](reference.md)

## API Endpoints

| Method | Path | Function |
| --- | --- | --- |
| GET | `/api/company-report/watchlist` | List watchlist companies |
| POST | `/api/company-report/index` | Index all disclosures for the watchlist |
| POST | `/api/company-report/chat` | Return an answer and sources for a question (set `provider` to `deepseek`) |
| POST | `/api/company-report/chat/stream` | Deliver request progress and the answer over SSE |
| POST | `/api/admin/news/fetch` | Index the latest news for the entire watchlist |
| GET | `/api/admin/documents` | List uploaded documents |
| POST | `/api/admin/documents` | Extract text from a PDF and index it |
| DELETE | `/api/admin/documents/{doc_id}` | Delete an uploaded document |
| GET | `/api/admin/indexed-chunks` | List indexed chunks |
| GET | `/api/admin/graph/filers?corpCode=` | List equity disclosure filers for the specified company |
| GET | `/api/admin/graph/related-companies?filerName=` | List other companies for which the specified filer has disclosed holdings |

- If dates are omitted, disclosure indexing queries the same period as `update`: from 7 days before the last successful run through today, or the most recent 2 years if there is no success record.
- To specify the disclosure period explicitly, send both `bgn_de` and `end_de` in `YYYY-MM-DD` format. An invalid date returns HTTP 422, an ingestion already in progress returns 409, and ingestion stopped due to reasons such as exceeding the DART quota returns 503.
- The chunk listing accepts `corpCode`, `sourceType`, `limit`, and `offset`. `sourceType=NEWS` returns news only.
- `textPreview` is the first 200 characters of the chunk body. Answers use the full chunk body.

### Chat Requests and Sources

- Requests require `question` and `corpCode`. You can also send `history`, `topK`, `provider`, and `agent`.
- To use DeepSeek, send `provider: "deepseek"`. The chat screen always sends this value along with `agent: true`.
- The API default for `agent` is `false`. On the default path, `topK` defaults to 4 with a maximum of 20. The agent determines the number of chunks through the search tool arguments.
- Conversation history is stored only in the browser's IndexedDB, per company. When the browser sends recent messages as `history`, the server rewrites the question based on that content.
- In the response, `answer` is the answer and `sources` are the sources. When `sources[].docType` is `NEWS`, `rceptNo` contains the article URL. Agent responses also include `toolCalls`. [Agent and Tools](agent.en.md)

```bash
curl -X POST http://localhost:8080/api/company-report/chat \
  -H 'Content-Type: application/json' \
  -d '{"question": "2025년 주당 배당금은?", "corpCode": "00126380", "provider": "deepseek", "agent": true}'
```

### Streaming Responses

```mermaid
sequenceDiagram
    participant UI as Chat screen
    participant API as FastAPI

    UI->>API: POST /api/company-report/chat/stream
    API-->>UI: text/event-stream
    loop While processing the request
        API-->>UI: event: flow · step progress
    end
    alt Answer generation succeeded
        API-->>UI: event: answer · ChatResponse
    else Answer generation failed
        API-->>UI: event: error · detail
    end
```

- The request body and final answer format are the same as `/api/company-report/chat`. The chat screen updates the request flow panel using `flow` events.
- `flow` contains `seq`, `id`, `t_ms`, `phase`, `step`, `node`, `from`, `title`, `detail`, and `tool`.
- Each server process handles up to 8 streams. New requests beyond this limit receive HTTP 429.
- If the screen disconnects, the server finishes the current call and then stops before entering the next processing step.

## Package Structure

```text
app/
├── main.py                       # FastAPI app and static screens
├── config.py                     # Environment variables and default settings
├── dependencies.py               # Service and client wiring
├── models.py                     # API request/response models
├── flow.py                       # Request flow events
├── redaction.py                  # Masking of sensitive values
├── watchlist.py                  # Watchlist
├── routers/                      # Chat, ingestion, and admin APIs
├── services/
│   ├── company_chat.py           # Question rewriting, retrieval, answering
│   ├── company_report_index.py   # DART disclosure ingestion and indexing
│   ├── disclosure_graph.py       # Disclosure relationship storage and lookup
│   ├── news_ingest.py            # News ingestion and indexing
│   ├── news_graph.py             # Article, publisher, and company linking
│   ├── admin_document.py         # PDF upload and indexing
│   └── indexed_chunk.py          # Indexed chunk lookup
├── agent/
│   ├── service.py                # Agent request handling
│   ├── loop.py                   # Model and tool execution loop
│   ├── tools.py                  # Built-in tool definitions
│   ├── executor.py               # Tool call validation and execution
│   ├── external_mcp.py           # External MCP tool connection
│   ├── mcp_pool.py               # External MCP session management
│   └── mcp_server.py             # Exposes built-in tools over MCP
├── guardrails/                   # Question checks, material cleanup, answer checks
├── eval/                         # Question generation, evaluation, and comparison CLI
├── ingest/                       # Disclosure batch CLI, ledger, state, notifications
├── dart/                         # Open DART API and disclosure XML parser
├── naver/                        # Naver News search and article parser
├── vector/                       # Chunking and Neo4j vector index
└── llm/
    ├── openai_compat.py          # DeepSeek API client
    ├── ollama.py                 # bge-m3 embeddings
    └── usage.py                  # LLM call usage logging

frontend/                         # Chat and admin screen sources
static/                           # Screen build output served by FastAPI
tests/                            # pytest tests
eval/                             # Evaluation gold sets and run results
data/                             # Ingestion state, index ledgers, uploaded files
```

## Operational Notes

| Topic | Details |
| --- | --- |
| Watchlist | Currently 22 companies. Company codes are managed in `WATCHLIST` in [`app/watchlist.py`](../../app/watchlist.py) |
| Spring Boot compatibility | API paths, camelCase fields, and the Neo4j schema are compatible. Existing indexes and the frontend can continue to be used |
| Duplicate ingestion | If the same Neo4j instance is shared, run disclosure ingestion only from the Python project. Running it from both sides can produce duplicate chunks |
| Index ledgers | Duplicates are detected by receipt number in `data/company-report-index.json` for disclosures, and by article URL in `data/news-index.json` for news |
| Disclosure source | Ingests DART `document.xml` |
| News scraping | Parses Naver search results and article pages. The default number of results fetched per company is 20; the parser may need adjustment if the page structure changes |
| Vector index | 1024 dimensions, based on `bge-m3`. |
| PDF upload | Default maximum of 30MB. |

## References

- [graphrag-tools-retriever](https://github.com/gongwon-nayeon/graphrag-tools-retriever) · Referenced for the news graph schema and the way search tools are grouped
- [Open DART API Guide](https://opendart.fss.or.kr/guide/main.do) · APIs for disclosure search, original document files, and financial data
