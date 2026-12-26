# Agent Tool Calling Design

[한국어 버전](2026-11-24-agent-tool-calling-design.md)

Date: 2026-11-24 · Target repository: `rag-company-report-py` · Branch: `feat/agent-tools`

## Why we are building this

**To improve answer quality** (user decision). Currently, chat runs a single vector search over disclosures for each question and answers from the top chunks. The first evaluation baseline (`eval/runs/20261121-011143_local_k6.json`, 32 Samsung Electronics questions) put numbers on the limits of this approach.

- Key fact inclusion rate (`fact_recall`) 0.248. For numeric questions, the supporting chunks are off-target, or the calculation (increase/decrease, difference) is wrong.
- Rate of finding the answer location under the strict criterion (`hit_strict`) 0.375. Many questions cannot reach the right section with a single search.
- Companies whose disclosures have not yet been ingested (8 as of 2026-11-24) have no grounding to answer from at all.

Letting the model pick the tools that fit the question (disclosure search, financial figures, disclosure list, graph, calculation, web search) and use them multiple times addresses these problems directly. The reference material is Stanford CS329Z Lecture 4, "Tool Use".

This work builds on the evaluation (`2026-11-19-rag-eval-design.md`). Whether it is an improvement is judged by running `compare` on the existing approach and the agent approach with the same answer set.

## Goals, non-goals, anti-goals

**Goals**
1. Implement the 6 tools once as Python functions and connect them to both answer models.
   - Local (Ollama): our code runs the loop using Function Calling (`tools` on `/api/chat`).
   - Claude (logged-in `claude` CLI): attach an MCP server (stdio) wrapping the same functions via `--mcp-config`. The loop runs inside the CLI.
2. Leave the existing fixed approach (one search → answer) as is, and add the agent approach as an option.
3. Make it possible to compare both approaches on the same answer set with the evaluation CLI, and add tool usage metrics.
4. Make it easy to switch to the Claude API (pay-as-you-go) later (user decision, 2026-11-24), because real services usually use the API. Switching to the API should require adding only one Claude connector (adapter), without changing the tool, tool trace, evaluation, or loop code. Follow "Model connection structure" below.

**Non-goals**
- Model training or fine-tuning. Toolformer-style "tool weights" are a training-time concept, so we do not cover them. Tool priority is controlled through tool descriptions and system prompt rules.
- The Claude API (pay-as-you-go) and agent frameworks like LangGraph. We decided to keep the subscription CLI (user decision). The CLI runs its own loop, so there is no place for a framework to fit in.
- Screen (frontend) changes. The screen source is not in this repository. Tool traces are added to the response, but not displayed on screen in phase 1.
- Agent handling of follow-up questions with conversation history. Phase 1 handles only single questions with the agent. If there is history, the question is rewritten as before, and the agent is run with the rewritten question.
- Replacing the local model and deciding its specs. To be decided separately later (user decision).
- Finishing data ingestion. This is in progress in a separate Claude session on the main checkout.

**Anti-goals** (cases treated as failure even if it works)
- The behavior or response format of the existing chat API changing (for requests that do not turn on the agent option).
- Using or requiring `ANTHROPIC_API_KEY`.
- The Tavily key ending up in the repository, logs, or result files.
- Answering from web search results when the disclosures contain the grounding. A web source appearing to be a disclosure source.
- Calling tools endlessly, or repeating a failed call with the same arguments (the Recovery failure on slide 67).

## Constraints

- **Billing/authentication:** Claude is called only through the `claude` CLI (subscription login) (`CLAUDE.md`). The Tavily key lives only in `TAVILY_API_KEY` in `.env` (it is already in the `.env` of both the main checkout and this working folder, and `.env` is in `.gitignore`). Add it to `.env.example` only with an empty value.
- **CLI behavior:** `claude -p` supports `--mcp-config`, `--strict-mcp-config`, `--allowedTools`, and `--output-format stream-json` (together with `--verbose`). This CLI version's `--help` has no max-turns option. So the tool call limit is counted on the MCP server side.
- **Local model:** Currently `qwen2.5:3b` (Ollama tool calling supported). There is a problem with input being truncated at about 2K tokens (26/32 questions in the baseline). The agent path makes input longer because tool descriptions and tool results are attached, so Ollama calls for the agent use options with a larger `num_ctx`. The default is 16384 (designer's judgment, configurable). The fixed-path chat options are not changed.
- **Data:** Of 22 companies, disclosure ingestion is done for 13, nearly done for Kia, and in progress for 8. Tools must return "none" without errors even for companies with no data.
- **Runtime environment:** Neo4j (Docker) and Ollama must be running. The MCP server is launched by the CLI as a child process per request. Therefore, the Neo4j connection and embedding client are created fresh inside the MCP server process.

## Approach

| Decision | Options considered | Choice and rationale |
|---|---|---|
| Model connection | A. One set of tools + Function Calling for local, MCP for Claude CLI / B. Function Calling for the local model only / C. Put the tool list in the prompt and parse JSON responses directly (common to all models) | **A** (user decision: keep the subscription CLI). B caps quality at the 3B model. C launches a new `claude -p` for each tool call, which is slow, and cannot use the model's native tool calling, so format errors increase. MCP is the only official way to give tools to the Claude CLI. |
| Billing | Subscription CLI / Claude API | **Subscription CLI** (user decision). With the API, we could unify on Function Calling alone and use the server web search tool and LangGraph, but it would incur pay-as-you-go charges. |
| Web search | Claude CLI built-in web search / Naver scraping / Tavily API | **Tavily** (user decision, key provided). Both models must use the same web search tool for evaluation conditions to be equal. So the CLI built-in web search is turned off. |
| Framework | LangGraph / build it ourselves | **Build it ourselves.** The Claude path's loop is inside the CLI, and the only loop we run is the local path (max 6 calls), so there is little to gain relative to the framework dependency. |
| Existing approach | Replace / coexist | **Coexist.** The agent approach is an option. Change the default only after the evaluation confirms an improvement. |

## Tools (6 in phase 1)

All tools live as plain Python functions in `app/agent/tools.py` (tentative name). Inputs are simple values that can be described by a JSON schema, and the output is a result object containing both the text to give the model and source metadata (structured). Both connection methods (Function Calling, MCP) use these functions and schemas as is. Tool definitions must live in only one place.

| Tool | What it does | Data source |
|---|---|---|
| `search_disclosures(query, corp_code, doc_type?, top_k?)` | Per-company vector index search. With `doc_type="NEWS"`, searches news only. | Neo4j vector index (reuses the current `CompanyChatService.retrieve`) |
| `get_financials(corp_code, year, report)` | Exact figures for key accounts such as revenue, operating profit, and net income. `report` is annual/half-year/Q1/Q3. | DART Open API financial information (e.g., single-company key accounts `fnlttSinglAcnt.json`). The exact endpoint and account selection are left to the builder. |
| `list_recent_disclosures(corp_code, since?, types?, limit?)` | Disclosure list, newest receipt date first (report name, receipt number, receipt date, type). | Neo4j `Report` nodes (`FILED_BY` relationship) |
| `query_ownership_graph(cypher)` | Aggregation, ranking, and intersection over shareholding-disclosure filer relationships. | The agent model writes Cypher directly, and the tool only executes it read-only (reuses `run_read_only_query`, keeps the `WRITE_CLAUSE` block). The graph schema and the current company's `corp_code` go into the tool description. |
| `calculate(expression)` | Arithmetic, growth rates, differences. | Safe arithmetic evaluation (no Python `eval`; only operations allowed via AST) |
| `web_search(query, max_results?)` | Finds information not in disclosures on the web. Returns title, summary, URL. | Tavily Search API (`TAVILY_API_KEY`) |

Common rules:
- `corp_code` accepts only companies in the watchlist (`app/watchlist.py`). Otherwise, return a tool error (do not raise an exception). The default is the company of the chat request.
- When a tool result is empty, clearly return "no results". This lets the model move on to another tool or answer that it doesn't know.
- A single tool's failure (timeout, DART error, Tavily error) is returned as an error result for that call and does not stop the whole question.
- Tool result text has a length cap, so the model input does not overflow. The cap value is left to the builder.

Why `query_ownership_graph` takes Cypher instead of a question (designer's judgment): currently, in Text2Cypher, the answer provider writes the Cypher. If this were moved into a tool that takes a question, on the Claude path the MCP server (already a child process of `claude -p`) would have to launch `claude -p` again. That is slow, increases subscription usage, and is prone to timeouts. Conversely, pinning it to Ollama would make the conditions of the two paths differ. If the agent model writes Cypher directly, there is no LLM call inside the tool, so it is deterministic and easy to unit test. Invalid Cypher is returned as an error result, and the model fixes it or moves on to another tool. The fixed path's VectorCypher fallback is not used on the agent path. The cost is that the 3B local model is not good at writing Cypher, but local is for comparison, so we accept this.

### Tool priority (system prompt rules)

"Tool weights" are a training concept, so we don't use them; instead, the rules below go into the system prompt and tool descriptions.
1. Use the disclosure tools (`search_disclosures`, `get_financials`, `list_recent_disclosures`, `query_ownership_graph`) first.
2. Use `web_search` only when the disclosure tools found no grounding, or when asked about information not in disclosures (stock prices, industry trends, etc.).
3. Use `calculate` when computing numbers.
4. State the grounding sources in the answer, and mark web sources distinctly as "web" sources.
5. If there is no grounding, do not make things up; answer that you don't know.

## Model connection structure (preparing for API switch)

Model connections come in two kinds. The agent service knows only these two, not any specific model directly.

- **Models where we run the loop:** implement a single-step interface that takes a message list and tool schemas and returns either a "final answer" or a "list of tool calls". The loop (tool execution, 6-call limit, repeat blocking, tool trace) is a single piece of shared code independent of the model. The phase 1 implementation is Ollama only. Later, adding the Claude API as an implementation of this interface reuses the same loop as is.
- **Connections where the model side runs the loop:** take the question and system prompt and return the final answer, with tool execution happening outside (the MCP server). The phase 1 implementation is the Claude CLI (MCP).

In both cases, tool execution goes through the same tool functions and the same tool trace format (JSON Lines, step 3 of the Claude path below). So the response's `sources`/`toolCalls` and the evaluation calculations are produced by the same code regardless of connection kind.

Tool schemas are defined in one place and converted into the format each connection needs (Ollama `tools`, MCP `inputSchema`, later Claude API `tools`). All three formats are based on JSON schema, so the conversion is thin.

Phase 1 does not build a Claude API implementation. Only verify with tests that the interface can accommodate it (a test that runs the shared loop with one fake implementation is enough).

## Execution flow

### Local path (Function Calling)
1. Send the system prompt, question, and tool schemas to `/api/chat` (`tools`).
2. If the response has `tool_calls`, run the corresponding tools, append the results as `role: "tool"` messages, and send again.
3. A response with no tool calls is the final answer.
4. Tool calls are capped at 6 per question. Beyond 6, call once more with an added instruction to answer without tools using the grounding gathered so far.
5. If the same tool is called a second time with the same arguments, do not execute it; return an error result saying "the same call was repeated".

Add one more method to `OllamaClient` that takes a message list and tool schemas and returns `tool_calls`. Do not change the return types of the existing `generate()` and `chat()`.

### Claude path (MCP)
1. Create an MCP config JSON (temp file) per request. The stdio server command runs `python -m app.agent.mcp_server` (tentative name) with this repository's Python. Pass this config via `--mcp-config`.
2. Call `claude -p` with the following options: `--strict-mcp-config` (blocks the user's other MCP servers), `--allowedTools` (only our 6 tools; all CLI built-in tools are blocked, including web search), `--output-format json`, `--system-prompt` (the rules above). Read the final answer from the CLI output.
3. **The tool trace is received via a separate file (designer's judgment).** Create a temp trace file path per request and pass it to the server as an environment variable in the MCP config. Each time the MCP server runs a tool, it writes one line (JSON Lines): sequence number, tool name, arguments, success flag, result text given to the model, structured source metadata (chunk `rcept_no`/`source_file`/`section_order`/`section_title`/`score`, web result title/URL, etc.). After the CLI finishes, build the response's `sources`, `toolCalls`, and the evaluation's retrieval metrics from this file. Rationale: putting source metadata into the result text the model sees makes input longer, and relying on the CLI's `stream-json` event format may break across CLI versions. The file approach is independent of the CLI output format, and if the local path uses the same trace format, the evaluation calculations for both paths are unified.
4. The tool call limit (6) and repeat call blocking are counted in-process by the MCP server. Beyond the limit, return an error result saying "limit exceeded, answer with the grounding gathered so far".
5. The Claude call timeout for the agent path is set longer than the existing 60 seconds. The default is 180 seconds (designer's judgment, configurable).

The MCP server is built with the official `mcp` Python SDK (FastMCP). It wraps the tool functions as is, and takes schemas from the tool definitions.

## API changes

- Add `agent: bool = False` to `ChatRequest`. When `false`, it takes exactly the same path as now.
- Add an optional field `toolCalls: list[ToolCallTrace] | None` to `ChatResponse` (name, arguments, success flag, result summary). It is `None` on the fixed path.
- Web sources go in as `SourceItem(docType="WEB", reportNm=title, rceptNo=URL)`. This matches the current rule where news sources put the article URL in `rceptNo` (designer's judgment).
- The screen is not changed in phase 1. The current screen does not send `agent`, so it behaves as before.

## Evaluation integration

- Add `--agent` to `python -m app.eval run`. Record the `agent` value in the result file's `config`.
- In agent run results, record `tool_calls` (tool name, arguments, success flag, order) in each question row.
- Retrieval metrics (`hit_strict`, `hit_loose`, `mrr`) are computed over the list formed by concatenating, in call order, the chunks returned by `search_disclosures` for that question. If `search_disclosures` was never called, treat it as an empty list (designer's judgment).
- The grounding text for `unsupported_numbers` includes all tool result text (including web search and financial figures).
- New metrics:

  | Metric | Definition |
  |---|---|
  | `tool_selection` | 1 if any of the question's `expected_tools` was used. Questions without `expected_tools` are excluded. |
  | `unnecessary_web` | 1 if web search was used when `expected_tools` does not include `web_search`. Lower is better. |
  | `tool_errors` | Number of tool calls that ended in an error result |
  | `tool_calls` | Number of tool calls |

- Add an optional field `expected_tools: list[str]` to answer set questions. It means "using any one of these is fine". The existing 32 questions leave this field empty in phase 1, and tool metrics are counted only for questions where it is filled in. Filling in values is subject to user review.
- Add the new metrics to `compare`'s direction indicators (`tool_selection` higher is better, `unnecessary_web`/`tool_errors` lower is better, `tool_calls` no indicator).
- Completion criterion: on the same answer set, run once without `--agent` and once with `--agent`, `compare` them, and keep the two result files. The agent being better than the existing approach is not a completion criterion. Making them comparable is the completion criterion.

## Tests

- Tool functions: unit test with Neo4j, DART, and Tavily replaced by fakes (empty results, company outside the watchlist, API errors, forbidden syntax in `calculate`).
- Local loop: have a fake Ollama return predetermined `tool_calls` to verify execution order, the 6-call limit, repeat call blocking, and the final answer.
- Claude path: unit test CLI command assembly (options, MCP config JSON) and trace file reading. Verify actual CLI calls only by manual smoke test. In the smoke test, be sure to confirm that tool calls are actually recorded in the trace file.
- MCP server: test that the tool list (`tools/list`) has 6 entries and the schemas match the tool definitions.
- Existing tests (174) must still pass.
- Include one test confirming the Tavily key does not appear in logs (masking the key in request logs the same way as `redact` in disclosure ingestion).

## Left to the builder

- Exact wording of tool descriptions and the system prompt
- The DART financial API endpoint, account name mapping, and consolidated/separate financial statement selection rules
- Format and length cap of tool result text
- File layout details (module split under `app/agent/`)
- Exact fields of `ToolCallTrace`
- How the MCP server creates the Neo4j driver and embedding client (whether to reuse `Container.build()`)
