# Attaching External MCP Servers as Agent Tools

[한국어 버전](2026-11-27-external-mcp-client-design.md)

2026-11-27 · Status: Approved

## Why

The user wants two things.

1. **Learn MCP from the client side.** This project currently has only an MCP server (`app/agent/mcp_server.py`), and even that is internal, used by the `claude` CLI. Nothing connects to an MCP server built by someone else and uses its tools.
2. **Improve answers.** This means both of the following:
   - **Raise accuracy on existing questions.** In the last evaluation, 9 of the 13–14 wrong answers on the existing path came from failing to find the right disclosure section. Values that DART provides through structured APIs, such as the largest shareholder, dividends, executives, and financial indicators, can be fetched precisely through live lookups rather than vector search.
   - **Answer questions that can't be answered today.** No current tool can answer questions about stock prices and trading volume.

## Goals

- The agent path uses some of the tools from two external MCP servers alongside the existing 6 tools.
  - **OpenDART MCP:** `opendart-mcp` 0.1.0 (RealYoungk). Exposes 83 DART APIs as tools.
  - **KRX market data MCP:** `pykrx-mcp` 0.1.3 (sharebook-kr, the organization that maintains pykrx). Provides 8 tools, plus 2 resources and 3 prompts.
- All three providers (`local`, `deepseek`, `claude`) see the same external tools with the same names and the same descriptions.
- Add questions that require the new tools to the answer set, and compare evaluation results from before and after attaching the tools.

## Non-goals

- The fixed RAG path (`agent=false`) is not changed.
- Our MCP server is not exposed remotely (over HTTP).
- The external servers' resources and prompts are not passed to the agent. Only tools are used. A separate script for reading them for learning purposes is allowed (builder's call).
- The external servers are not forked or modified. They are used as-is, with versions pinned.

## What counts as failure (even if it technically works)

- The DART API key ends up anywhere in model input, answers, logs, trace files, or evaluation result files.
- The added tools noticeably lower the number of correct answers or the tool-selection accuracy on the existing 52 questions.
- An external server failing to start or being slow causes the whole chat to fail. Without external tools, the agent must answer with the existing 6.

## Constraints

- **Free only.** Both servers are free. OpenDART uses the key we already have (10,000 calls per day). pykrx needs no key.
- **Claude is used only through the subscription CLI.** No API key (`CLAUDE.md`).
- **The MCP SDK versions differ.** This repository uses `mcp` 2.3. Both external servers are written with 1.x's `FastMCP` and do not start under 2.x. So they are not installed into the same virtual environment; instead, they are launched separately with `uvx --with "mcp<2" <package>@<version>`. Communication between the 2.3 client and the 1.x servers worked correctly in the checks below.
- **The runtime environment must have `uv`.** The first run downloads the packages.

## Checks done before attaching (2026-11-27, run by hand)

| Item | Result |
| --- | --- |
| Outbound destinations | The only address `opendart-mcp`'s code connects to is `https://opendart.fss.or.kr/api`. `pykrx-mcp`'s own code contains no addresses; the pykrx library connects to KRX and Naver Finance. Neither package uses `subprocess`, `eval`, or file writes. |
| Startup time | Once cached, about 0.3 s for `opendart-mcp` and about 0.6 s for `pykrx-mcp` (through initialization and listing tools). |
| OpenDART tools | Largest shareholder, dividends, executives, and single-company financial indicators all returned values from Samsung Electronics' 2025 annual report. |
| OpenDART tool definition size | All 83 together are about 44,000 characters. Passing all of them would greatly increase the input on every call. |
| OpenDART error representation | When there is no data, it returns `{"status": "013", "message": "조회된 데이타가 없습니다."}` in the body with `is_error=false`. |
| OpenDART key exposure risk | The client calls `raise_for_status()` on HTTP errors. The httpx exception message includes the request URL, and the URL contains `crtfc_key`. FastMCP returns exception messages as tool results, so the key can reach the model. |
| pykrx tools | **Working:** `get_stock_ohlcv` (daily open, high, low, close, volume) and `get_market_ticker_name`. **Failing:** `get_market_cap_by_date`, `get_market_fundamental_by_date`, and `get_market_trading_value_by_date` return "데이터 없음" (no data) for both recent dates and January 2025. The KRX Information Data System response was not JSON (log: "Expecting value"). Market cap, PER/PBR, and trading value by investor type cannot be obtained through this server. |
| pykrx error representation | Even on failure, `is_error=false`, and the body JSON has an `"error"` key. |

## Approaches considered

| Approach | Description | Assessment |
| --- | --- | --- |
| **A. Make our app an MCP client (chosen)** | The agent connects to the external servers, gets their tool lists, and attaches only the selected tools next to the existing ones. All three providers use the same tools. | **User's choice.** The benefit reaches DeepSeek (the path other people will use), and we build the MCP client structure ourselves. |
| B. Add only to the Claude CLI config | Put the external servers in `--mcp-config`. Almost no code is added. | The DeepSeek path stays the same, so it does nothing for service quality. There is also no place to insert key redaction, argument pinning, or error cleanup. |
| C. Call external MCP like a library inside our own tool | Build our own tool such as `get_market_data` and call MCP inside the function. | The model doesn't know MCP exists. This is far from the goal of learning MCP. |

## Design

### One-line summary

External MCP tools are wrapped as the same `ToolSpec` used today. Then both the Function Calling loop (`loop.py`) and our MCP server (`mcp_server.py`) see the new tools without any code changes. The only difference is that `ToolSpec.run` calls the external MCP server's `tools/call` instead of calling a Python function directly.

```mermaid
flowchart LR
    subgraph agent["Agent (one request)"]
        loop["loop.py<br/>(local · deepseek)"]
        ours["mcp_server.py<br/>(launched by claude CLI)"]
        exec["ToolExecutor"]
    end
    loop --> exec
    ours --> exec
    exec --> builtin["6 existing tools"]
    exec --> adapter["External tool adapter<br/>(wrapped as ToolSpec)"]
    adapter -->|"MCP stdio<br/>uvx --with mcp<2"| dartmcp["opendart-mcp"]
    adapter -->|"MCP stdio<br/>uvx --with mcp<2"| krxmcp["pykrx-mcp"]
    dartmcp --> dartapi["OpenDART API"]
    krxmcp --> krx["KRX · Naver Finance"]
```

On the Claude path, our MCP server becomes **both an MCP server and an MCP client**. From the CLI's point of view, all tools come from our single server, and our server relays to the external servers. So the `--allowedTools` list only needs the new tool names added under our server name (`mcp__company-report-tools__...`).

### External servers and tool lists live in one table in the code

Keep a registry table (e.g., `app/agent/external_mcp.py`) that records the following for each server:

- Server name and launch command (version-pinned, e.g., `uvx --with "mcp<2" opendart-mcp@0.1.0`)
- Environment variables to pass to the child process. `OPENDART_API_KEY` comes from the `dart_api_key` setting.
- The tools to expose (allowlist), and for each tool, the name and description the model will see

**Tools to expose in the first pass (proposed).** Adding 5 to the existing 6 makes 11.

| Name shown to the model | External tool | Purpose |
| --- | --- | --- |
| `dart_largest_shareholder` | `opendart-mcp` `get_largest_shareholder` | Holdings of the largest shareholder and related parties |
| `dart_dividend` | `opendart-mcp` `get_dividend_info` | Dividend per share, payout ratio |
| `dart_executives` | `opendart-mcp` `get_executive_status` | Executive roster |
| `dart_financial_index` | `opendart-mcp` `get_single_financial_index` | Financial indicators such as profitability, stability, and growth |
| `krx_stock_price` | `pykrx-mcp` `get_stock_ohlcv` | Daily stock price and volume over a period |

The `dart_` and `krx_` prefixes keep names from colliding with existing tools or with each other. Names follow the OpenAI function name rules (letters, digits, `_`, `-`; 64 characters or fewer). Descriptions are not copied from the external servers; we rewrite them briefly in Korean. The external descriptions are long and center on string-code argument formats, which easily confuses the model.

### The company argument is hidden from the model and filled in by us

Existing tools are scoped to the company in the current conversation. External tools work the same way.

- The `corp_code` of `opendart-mcp` tools is removed from the schema, and the request's `corp_code` is injected at execution time.
- `pykrx-mcp`'s `ticker` is also removed from the schema and injected from `WATCHLIST`'s `stock_code`.
- Code values that are hard for the model to choose, such as `reprt_code`, are presented as `annual`·`half`·`q1`·`q3` options, as in the existing `get_financials`, and converted before being passed on.

Questions comparing other companies are out of scope for the first pass. Existing tools also block companies outside the watchlist.

**Arguments the model chooses (designer's call).**

| Tool | Arguments the model passes | Values we pin or convert |
| --- | --- | --- |
| `dart_largest_shareholder`, `dart_dividend`, `dart_executives` | `year` (integer, 2015 or later), `report` (`annual`·`half`·`q1`·`q3`, default `annual`) | Inject `corp_code`, pass `bsns_year` as a string, convert `reprt_code` via `REPORT_CODES` |
| `dart_financial_index` | The two above + `category` (`profitability`·`stability`·`growth`·`activity`) | Convert to `idx_cl_code` (`M210000`·`M220000`·`M230000`·`M240000`) |
| `krx_stock_price` | `start_date`, `end_date` (`YYYY-MM-DD`). Period of at most 31 days | Inject `ticker`, convert dates to `YYYYMMDD`. `adjusted` keeps its default of `true`. That is the path verified to work; in pykrx, `false` goes through the failing KRX path. 31 days of daily rows fit within 4,000 characters as single-line JSON. |

If the period exceeds 31 days, an error is returned before execution so the model shortens the period and calls again.

### Results are cleaned up before reaching the model

External results are not passed through as-is; they go through the following steps:

1. **Key redaction.** Replace the DART key with `***` in result text and error messages. Redact both the pattern handled by the existing `redact()` in `app/ingest/notify.py` (`crtfc_key=...`) and the key string itself. Trace records and evaluation files also receive only this cleaned text.
2. **Error detection.** The following are turned into `ToolResult(ok=False)`:
   - MCP `is_error=true`.
   - The DART body's `status` is not `000`. Show the message along with it (e.g., "013 조회된 데이타가 없습니다").
   - The pykrx body JSON has an `error` key.
3. **Shrinking.** Rewrite indented JSON as single-line JSON and drop repeated fields the model doesn't need (`corp_code`, `corp_cls`, `corp_name`, etc.). Then apply the existing 4,000-character cap of `ToolResult.of`.
4. **Sources (designer's call).** The response model (`SourceItem`) and the UI are not changed. Add a `kind == "external"` branch to `_collect_sources` in `app/agent/service.py`.
   - For DART results, build `SourceItem(corpName=<company name>, reportNm="DART API · <tool description>", rceptNo=rcept_no, docType="DART_API")` using the `rcept_no` from the result rows.
   - For KRX results, build `SourceItem(reportNm="KRX 시세 (pykrx) <start date>~<end date>", docType="KRX")`.
   - The UI shows `docType` as a tag, so these are distinguishable without frontend changes.

**The key is redacted outside results too (designer's call).** Only the necessary environment variables are passed to the child process (`OPENDART_API_KEY`, `PATH`, `HOME`, and the `uv` cache path). The child's stderr is not passed straight through; it is captured, redacted, and then logged (`stdio_client`'s `errlog`). The place in `app/agent/claude_agent.py` that puts stderr into the exception message when the CLI fails goes through the same redaction.

### Connections are opened and closed per request

External servers are not launched when an agent request starts. A server is launched **the first time one of its tools is called**, and closed when the request ends. Startup costs 0.3–0.6 s, so launching per request is acceptable. Keeping long-lived connections across the whole app would require disconnect detection and reconnection code; the first pass avoids that complexity. Our MCP server on the Claude path is also already launched per request, so the lifetimes match.

The tool list (schemas) must be known without launching the servers, because tool definitions have to be sent to the model first. So the schemas of the exposed tools are written directly in the registry table. A test (or a startup check) verifies that they match the schemas the servers return.

`ToolSpec.run` is a synchronous function, while the MCP client is asynchronous. A bridge is needed to call the async session from synchronous code. The builder chooses how (e.g., an event-loop thread that lives for the duration of the request, `anyio.from_thread.start_blocking_portal`).

### Chat continues even on failure

- If an external server fails to start (no `uv`, package download failure) or times out, only that call returns `ok=False` with "외부 도구 사용 불가" (external tool unavailable). The model keeps answering with the existing tools.
- The `agent_external_mcp` setting turns all external tools on or off. When off, they are also removed from the tool list. **The default at merge time is off (user's decision).** It is turned on once the evaluation below passes. The 2026-11-27 evaluation passed, so the default was changed to on.
- The call limit (`agent_max_tool_calls`, 6 calls) counts external tools the same way. Calls with `ok=False`, such as DART `013` (no data), also count as one. `ToolExecutor` is not changed. Repeat blocking applies only to identical arguments, so the model is not prevented from calling again with a different year. Whether to raise the limit will be decided after seeing evaluation results.
- If `krx_stock_price` doesn't behave as it did during the checks at implementation time, drop only that tool and proceed. The 4 DART tools stay.

### Tool name lists

`TOOL_NAMES` stays as the existing 6, and the external tool names come from the registry table. Create one combined "known tool names" list from both.

- Answer-set validation (`expected_tools`) checks against this combined list regardless of the setting.
- `--allowedTools` and the tool list sent to the model include external tools only when the setting is on.
- When evaluating with external tools off, the new questions are still run. Their scores become the "without external tools" baseline.

### System prompt

Add the following to the tool usage rules (`app/agent/prompts.py`):

- For fixed items such as the largest shareholder, dividends, executives, and financial indicators, use the `dart_*` tools first.
- For stock prices and trading volume, use `krx_stock_price`. Remove "stock price" from the `web_search` examples in existing rule 2.

### Evaluation

1. **Regression on the existing 52 questions.** Run the DeepSeek agent with external tools on and off, and compare the number of correct answers and tool selection. This requires OpenRouter credits.
   - **Criteria for turning it on (user's decision).** If correct answers on the existing 52 questions drop by no more than 2 compared to the off state, and correct answers on the new questions increase compared to the off state, change the `agent_external_mcp` default to on. 2 questions is treated as the run-to-run noise range of a single run.
   - If the criteria aren't met, revise the tool descriptions and system prompt, or drop tools that don't help, and measure again.
2. **New questions.** Add questions that require the new tools. To allow new tool names in `expected_tools`, widen the tool name check in `app/eval/dataset.py` to the new list.
   - Questions such as largest-shareholder stake, dividend per share, number of executives, and financial indicators. The answers are DART values, and the basis (e.g., the 2025 annual report) is stated in the question.
   - Stock price questions are pinned to past dates (e.g., "2026년 11월 20일 종가" — closing price on November 20, 2026) so the answers don't change.
3. Record results in `docs/rag-quality-history.md`.

### Documentation

- Add the two external MCP servers to the overall diagram and the agent path diagram in `docs/architecture.md`.
- Update the agent tools table and the `.env` description in the README.

## Tests

- **Adapter unit tests.** Launch a small fake MCP server (stdio) inside the tests. Verify:
  - Only tools in the allowlist are exposed.
  - `corp_code` and `ticker` are injected.
  - `status` errors and the `error` key become `ok=False`.
  - The key is redacted from results and traces.
  - When a server fails to start, the call ends with `ok=False`.
- **Schema match test.** Verify that the schemas in the registry table match the actual external servers' `tools/list`. This needs network access and `uv`, so it is marked and skipped in the default run.
- **Manual smoke test.** Ask all three providers "삼성전자 2025년 주당 배당금" (Samsung Electronics 2025 dividend per share) and "2026-11-20 종가" (closing price on 2026-11-20), and check the answers and sources.

## Left to the builder

- How to implement the sync/async bridge
- The exact list of fields to drop from results
- The timeout value (per external call)
- Whether to add a script for reading the external servers' resources and prompts for learning purposes
