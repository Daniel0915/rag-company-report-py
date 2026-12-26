# Answer Evaluation (Eval)

[한국어 버전](evaluation.md)

```mermaid
flowchart LR
    gen["generate<br/>Generate candidate questions"] --> review["Human reviews candidates.yaml<br/>ok or drop"]
    review --> accept["accept<br/>Apply to dataset.yaml"]
    accept --> run["run<br/>DeepSeek default path or agent<br/>Optional · Claude grading"]
    run --> result["eval/runs/*.json<br/>Save results"]
    result --> compare["compare<br/>Compare two runs"]
```

Evaluation runs without the FastAPI server. Answer evaluation requires Neo4j, Ollama `bge-m3`, and a DeepSeek API key. Question generation and optional grading use the logged-in `claude` CLI as the evaluation tool.

## Generating and Reviewing Candidate Questions

```bash
uv run python -m app.eval generate --corp 00126380
# Run after reviewing eval/candidates.yaml.
uv run python -m app.eval accept
```

- `generate` creates candidate questions from the disclosures of the specified watchlist company and appends them to `eval/candidates.yaml`. It skips sections that already appear in the candidates or the gold dataset.
- During review, refine the questions and answers, then mark questions to keep with `review: ok` and questions to discard with `review: drop`.
- `accept` moves approved questions to `eval/dataset.yaml` and deletes discarded questions from the candidates.

| Question generation setting | Behavior |
| --- | --- |
| Default allocation (up to 30 questions) | A 12 · I 8 · B 5 · D 3 · J 1 · E 1 |
| `--quota A=6,I=4` | Changes the per-type allocation. Any shortfall is filled from A |
| `--seed 42` | Used to select the same disclosure sections from the same data |

- **Do not edit during generation.** `generate` rewrites `eval/candidates.yaml` each time it adds a question.
- **YAML comments.** `generate` and `accept` do not preserve comments in the files they rewrite.

## Questions Added Directly to the Gold Dataset

- Add unanswerable questions directly to `eval/dataset.yaml`. Wrap `corp_code` in quotes so the leading zeros are preserved.

```yaml
- id: m0001
  corp_code: "00126380"
  question: 삼성전자의 2030년 예상 배당금은?
  answerable: false
  origin: manual
```

- For `expected_tools`, pick names from the [agent tool list](agent.en.md#the-13-tools). If the agent uses at least one of the expected tools, `tool_selection` is 1.
- In agent evaluation, questions with an empty `expected_tools` are excluded from the `tool_selection` and `unnecessary_web` aggregates.
- Answerable questions require `must_include`. If the evidence is not in the original disclosure text, you can fill in `expected_tools` and leave `expected_sections` empty. In that case, the question is excluded from the retrieval metric aggregates.

```yaml
- id: m0002
  corp_code: "00126380"
  question: 삼성전자 2024년 영업이익은?
  answerable: true
  origin: manual
  expected_tools: [get_financials]
  # For real questions, fill in must_include and the required answer and evidence fields.
```

## Running and Comparing Evaluations

For DeepSeek evaluation, specify `--provider deepseek` explicitly. The agent and external MCP tools are enabled by adding options to the command.

```bash
uv run python -m app.eval run --provider deepseek
uv run python -m app.eval run --provider deepseek --agent
uv run python -m app.eval run --provider deepseek --agent --external-mcp
uv run python -m app.eval run --provider deepseek --judge claude
uv run python -m app.eval compare eval/runs/A.json eval/runs/B.json
```

| Run option | Behavior |
| --- | --- |
| `--top-k 6` | Number of retrieved chunks for the default path. The default is 6 |
| `--corp CODE` | Evaluates only the questions for the specified company |
| `--agent` | Runs via the agent path. The number of retrieved results is set by tool arguments |
| `--external-mcp` | Adds external MCP tools to agent evaluation. Off by default in evaluation |
| `--judge claude` | Adds correctness and faithfulness grading on top of rule-based grading. The default grading model is `opus` |
| `--temperature`, `--seed` | Recorded in the run settings. Not passed to DeepSeek calls |

- Results are saved as JSON in `eval/runs/`. File names include the run time and retrieval settings; agent and external MCP runs get the suffixes `_agent` and `_ext`, respectively.
- Immediately after a run, overall and per-disclosure-type metrics are displayed along with the number of questions included in the aggregates. If any questions failed grading, the count and the first error are displayed.
- `compare` shows metric changes, the question count per run (`n_A`, `n_B`), and the questions that improved or regressed.
- If the gold dataset or index state differs, `compare` displays the differences. If the question counts differ, check the aggregation scope.

The project's evaluation records are available in the [RAG quality improvement history](../rag-quality-history.en.md).

## Company Relationship Graph Scoring

```bash
uv run python -m app.eval kg-score
```

- This command compares the relationship graph stored in Neo4j directly against `eval/kg_gold.yaml` and requires no LLM calls.
- The gold set consists of 10 equity investments between watchlist companies and 15 pairs of companies belonging to the same business group. A reviewer transcribed them from the tables in the original business reports before seeing the extraction results.
- It outputs precision and recall for investment and affiliate relationships, along with the shareholding-ratio match rate. On the final graph, every metric is 1.000.
- The 8 relationship questions (`g0001`–`g0008`) are included in the answer gold dataset (`eval/dataset.yaml`) and are evaluated together with the other questions. The gold dataset contains 72 questions in total.
- You can also check the final graph size and answer evaluation scores. [Measurement results for company relationship extraction](rag.en.md#measurement-results)

## Runs Where Grading Stopped Midway

When the Claude subscription usage limit is reached, grading of the remaining questions stops. Because result files do not store the raw output returned by tools, retrying grading requires rerunning from answer generation under the same conditions. Scores for ungraded questions are left empty.

| Run file | Code | Status |
| --- | --- | --- |
| `20261201-104508_deepseek_k6_agent_ext.json` | `bffd9fd` | 26 questions graded (18 correct). There was 1 empty answer |
| `20261201-104508_deepseek_k6_agent_ext_codex_core_audit.json` | `bffd9fd` | Codex checked the 72 answers from the run above against the gold dataset's key facts, figures, subjects, and periods. The result is 55/72 (existing 47/64, relationship 8/8); faithfulness was excluded from the scope of this calculation |
| `20261201-133627_deepseek_k6_agent_ext.json` | `bffd9fd` | All 72 questions graded. Correct: 52/72 (existing 44/64, relationship 8/8) |
| `20261201-151857_deepseek_k6_agent_ext.json` | `b97a696` | All 72 questions graded. Final result: 52/72 (existing 44/64, relationship 8/8) |
| `20261201-170802_deepseek_k6_agent_ext.json` | `b97a696` | Stopped after grading 9 questions. Excluded from the result aggregates |

Codex's answer check and Opus grading apply different criteria, so interpret each on its own terms.

## Metrics

| Metric | Meaning |
| --- | --- |
| `hit_strict` / `hit_loose` | Rate at which the expected section was retrieved. `loose` also accepts the same heading from a different report |
| `mrr` | Higher score the higher the rank of the first matching section |
| `fact_recall` | Proportion of key facts included in the answer |
| `false_refusal` | Rate of refusing to answer answerable questions. Lower is better |
| `correct_refusal` | Rate of refusing to answer questions that cannot be answered from the evidence. Higher is better |
| `unsupported_numbers` | Average number per question of numbers that appear in neither the question nor the evidence. Lower is better |
| `prompt_tokens` | For the DeepSeek agent, records the maximum input token count among the calls for each question. The default path does not populate this field |
| `usage` (per question) | Number of DeepSeek calls with recorded usage, plus total input and output tokens. Grading calls are excluded from the aggregate |
| `faithfulness` | Aggregated only with `--judge claude`. Proportion of factual claims in the answer that are supported by the evidence |
| `judge_correct` | Aggregated only with `--judge claude`. Rate of answering correctly or appropriately refusing unanswerable questions |
| `tool_selection` | Rate at which the agent called at least one expected tool |
| `unnecessary_web` | Rate of calling `web_search` when it is not in the expected tool list |
| `tool_errors` | Average number of failed calls (`ok=false`) per question for the agent |
| `tool_calls` | Average number of tool calls per question for the agent |

- Retrieval metrics for the default path are computed over the top `--top-k` chunks. Agent evaluation collects the chunks returned by `search_disclosures` in call order and computes the metrics over them.
- The official DeepSeek API does not include cost in its responses. `usage.cost_usd` in the results is recorded as 0; check actual spending in the DeepSeek console.
