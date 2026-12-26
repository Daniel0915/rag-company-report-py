# RAG Answer Quality Evaluation (Eval) Design

[한국어 버전](2026-11-19-rag-eval-design.md)

Date: 2026-11-19 · Target repository: `rag-company-report-py`

## Why we are building this

The goal is to improve the answer quality of the company report chatbot. There are two objectives.

- **Reduce hallucinations.** The bot should not invent content that is not in the disclosures, and it should say it does not know when there is no answer.
- **Provide accurate information.** Numbers, periods, units, and facts should match the disclosures.

Evaluation scores are used for iterative improvement. Change one setting or prompt, run the evaluation, and check whether the score goes up. Known improvement candidates are as follows.

- Ollama `num_ctx` is not set, so input is truncated at about 2K tokens. In an actual measurement, `prompt_eval_count` was 2,050.
- topK, chunk size and overlap, reranker, system prompt, answer model

We do not do post-training, which changes model weights. This evaluation measures the retrieval and prompt pipeline on top of a fixed model.

## Goals, non-goals, and anti-goals

**Goals**
1. Score retrieval and answers against a fixed gold dataset.
2. Save run results to files and compare two runs.
3. Auto-generate most of the gold dataset and have a human review it.
4. Record per-stage results so retrieval failures can be distinguished from generation failures.

**Non-goals**
- This work does not include the quality improvements themselves, such as `num_ctx` or a reranker. Each improvement is pursued separately on top of this evaluation.
- No admin UI, API endpoint, or CI integration.
- Conversation history (follow-up question rewriting) is not evaluated. Every item is a single question.
- News (`doc_type=NEWS`) is not evaluated. News keeps being collected, so its answers are not fixed.

**Anti-goals** (cases treated as failures even if they technically work)
- Introducing the evaluation changes the behavior or response format of the existing chat API
- Using or requiring a pay-as-you-go API key such as `ANTHROPIC_API_KEY`
- Scores go up while actual quality stays the same. For example, we must be able to catch a system that answers "I don't know" to everything just to raise the refusal score. That is why we also measure the rate of false refusals on items that have an answer.

## Constraints

- Claude is called only through the logged-in `claude` CLI (`app/llm/claude_cli.py`) (`CLAUDE.md`). The CLI's default timeout is 60 seconds (`CLAUDE_TIMEOUT_SECONDS`), so generation and judging calls for evaluation use a separate, longer timeout (e.g., 180 seconds).
- Running the evaluation requires Neo4j and Ollama to be running. The FastAPI server is not needed.
- The gold dataset is built only from companies that have data. The all-type backfill is proceeding company by company, and Samsung Electronics (`00126380`) is done. Samsung Electronics' chunk composition is as follows (checked 2026-11-20).

  | Type | Chunks | Reports |
  |---|---|---|
  | Equity disclosures (`pblntf_ty=D`) | 23,100 | 3,526 |
  | Periodic disclosures (`pblntf_ty=A`) | 6,142 | 9 |
  | Other disclosures (`pblntf_ty=J`) | 2,244 | 70 |
  | Exchange disclosures (`pblntf_ty=I`) | 871 | 129 |
  | Other disclosures (`pblntf_ty=E`) | 657 | 22 |
  | Major event reports (`pblntf_ty=B`) | 101 | 18 |
  | No type (no `Report` in the graph) | 12 | 2 |
  | News (`doc_type=NEWS`) | 126 | 40 |

- The disclosure type comes from the chunk's `metadata.pblntf_ty`. Chunks indexed earlier (760 for Samsung Electronics) do not have this value, so in that case we look up `Report.pblntf_ty` in the graph via `metadata.rcept_no`. If neither exists, the chunk's type is unknown.
- Weekly collection keeps growing the index. Even without changing any settings, retrieval scores can change as competing chunks increase.

- Chunk IDs change on reindexing. Answer evidence is specified not by chunk ID but by **disclosure section**. The section key is `(rcept_no, source_file, section_order)`, and `section_title` is stored alongside it. `source_file` is needed because a single disclosure zip contains several XML files, such as the main body and the audit report, and `section_order` restarts at 0 in each file. In the Samsung Electronics data, 12 sections collide when using only `(rcept_no, section_order)`.

## Approach

We decided four things: the gold dataset, item sourcing, scoring, and execution form.

| Decision | Options considered | Choice and reason |
|---|---|---|
| Gold dataset | A. Write by hand / **B. Auto-generate, then review** / C. Collect real questions | **B**. The evidence section is fixed at generation time, so retrieval scoring is accurate. However, unanswerable questions are hard to generate automatically, so **the user writes them by hand**. C has no data to collect because conversation history lives only in the browser. |
| Item sourcing | **A. Fixed count per disclosure type** / B. Random over all chunks / C. Periodic disclosures (A) only | **A** (user decision, 2026-11-20). The default 30 items are split as periodic A 12, exchange I 8, major event B 5, equity D 3, other J 1 · E 1. This directly measures the latest results (I) and major decisions (B), which are the purpose of all-type collection. With B, 70% of chunks are equity disclosures, so most items would be equity disclosure questions and I · B would barely appear. C does not evaluate the newly collected data. Trade-off: the overall score is not an average over the real question distribution but the score on a "predetermined exam." We accept this because the purpose of the evaluation is before/after comparison on the same gold dataset. |
| Scoring | A. Claude CLI judging / B. Local qwen judging / **C. Rule-based scoring** | **C as default, A as an option**. Every run uses rule-based scoring, which is fast and deterministic, and Claude judging is turned on only when a closer check is needed. B is a 3B model, so its judging is unstable, and it would be grading its own answers. |
| Execution form | **A. CLI + files** / B. Admin API + UI / C. pytest | **A**. Best fit for repeated runs and comparison, and usable directly in VS Code. With B, the frontend source lives in a different repository and long jobs need background processing. C only records pass/fail, so score changes cannot be seen. |

## Usage flow

```bash
# 1) Auto-generate candidate items (uses Claude CLI)
python -m app.eval generate --corp 00126380            # default 30 items, fixed count per type
python -m app.eval generate --corp 00126380 --quota A=6,I=4   # specify per-type counts directly
#    → appended to eval/candidates.yaml

# 2) Review eval/candidates.yaml in VS Code
#    Edit items, set review: ok for items to keep and review: drop for items to discard
#    Add unanswerable questions directly to eval/dataset.yaml

# 3) Move reviewed items into the gold dataset
python -m app.eval accept
#    → moves review: ok items to eval/dataset.yaml and removes them from candidates.yaml

# 4) Run the evaluation
python -m app.eval run --provider local --top-k 6            # rule-based scoring only
python -m app.eval run --provider local --top-k 6 --judge claude
#    → eval/runs/<timestamp>_<provider>_k<topK>.json + terminal summary table

# 5) Compare two runs
python -m app.eval compare eval/runs/A.json eval/runs/B.json
#    → per-metric changes, and the list of items that went from pass to fail
```

## Gold dataset format (`eval/dataset.yaml`)

```yaml
- id: q0001
  corp_code: "00126380"
  question: 삼성전자 2024년 연결 기준 매출액은 얼마야?
  answerable: true
  expected_answer: 2024년 연결 기준 매출액은 300조 8,709억원이다.
  must_include: ["300조 8,709억"]        # key facts for rule-based scoring. Write numbers with their units
  expected_sections:
    - rcept_no: "20250311001085"
      source_file: "20250311001085.xml"
      section_order: 12
      section_title: "1. 사업의 개요"     # the parent chapter name (II. 사업의 내용) is not stored
  pblntf_ty: A                           # type of the evidence disclosure. Used for per-type metric aggregation
  origin: generated                      # generated | manual

- id: m0001
  corp_code: "00126380"
  question: 삼성전자의 2030년 예상 배당금은?
  answerable: false                      # item whose answer is not in the disclosures
  origin: manual
```

The numbers and receipt numbers in the example are only to illustrate the format.

- If `answerable: false`, `must_include` and `expected_sections` are not used.
- `candidates.yaml` uses the format above plus `review: pending | ok | drop` and `source_chunk_text`, the source used for generation. `source_chunk_text` is for viewing the original text during review and is removed on `accept`.

## Auto-generation (`generate`)

1. Split the target company's disclosure chunks (DART chunks with no `doc_type`) by `Report.pblntf_ty`, and randomly pick the assigned number for each type. The default allocation is A 12, I 8, B 5, D 3, J 1, E 1 (30 total), changeable with `--quota`. Chunks with an unknown type are not sampled. Chunks that are too short (e.g., under 200 characters) are excluded. A section is never sampled twice.
   - If a type has fewer sections available than its allocation, sample as many as exist and fill the shortfall from periodic disclosures (A). Print the number actually sampled per type (designer's call).
2. For each chunk, ask the Claude CLI: "Write one question that can be answered from this excerpt alone, its answer, and the key facts, as JSON. Do not copy sentences from the original; write the question the way an investor would actually ask it. Include a clear period (year · quarter · date) in the question, and do not use words like 'recent' (최근) or 'this' (이번)."
   - Reason for requiring a period: when weekly collection brings in new preliminary results, the answer to a question like "What were the most recent quarter's results?" changes. Pinning the period keeps the gold dataset correct (designer's call).
3. Parse the response JSON and append it to `candidates.yaml`. The evidence section is the sampled chunk's `(rcept_no, source_file, section_order, section_title)`, and the disclosure type is stored as `pblntf_ty`. Chunks whose response fails to parse are skipped, and the count is printed.
4. When rerun for the same company, sections already in the gold dataset or candidates are avoided. `--seed` makes the random selection reproducible.

## Execution (`run`)

Each item goes through the same path as a real chat, but without conversation history.

1. **Retrieval:** Fetch the top-topK chunks using the retrieval step split out of `CompanyChatService`.
2. **Answer:** Using the same service's answer step, the selected provider answers after graph enrichment and the system prompt.
3. **Scoring:** Apply rule-based scoring, and add Claude judging if `--judge claude` is set.
4. An error on one item does not stop the whole run. The error is recorded on that item and the run moves on.

### Reducing result variance

Currently `OllamaClient` does not set temperature or seed, so answers differ every time even if nothing changes. The local provider calls Ollama twice per item (Text2Cypher router, answer), and both calls vary. As is, `compare` would report items that changed by chance as "regressed."

So `run` calls Ollama with **temperature 0 and a fixed seed** by default (designer's call).
- These values apply only to evaluation runs and do not change the chat API's behavior. Add an optional argument to `OllamaClient` for passing per-call options, with defaults unchanged from today.
- To measure under the same conditions as the production settings, override with `--temperature` and `--seed`. The values actually used are recorded in the run configuration in the results file.
- Lowering the production chat temperature is itself a separate improvement candidate to experiment with on top of the evaluation.
- Gemini and the Claude CLI cannot fix a seed. Read comparison results for those providers with variance in mind.

### Required code changes

Split `CompanyChatService.chat()` (`app/services/company_chat.py:110`) into two public methods.
- `retrieve(question, corp_code, top_k) -> list[Document]`: the current retrieval logic, including the news keyword filter
- `answer(question, corp_code, context, provider) -> str`: graph enrichment, system prompt assembly, provider call

`chat()` then calls rewrite, `retrieve`, and `answer` in sequence, with unchanged behavior and responses.

Provide a way for `OllamaClient` to also return the number of input tokens Ollama actually read (`prompt_eval_count`), so it can be recorded in evaluation results. For example, add another method that returns metadata. Do not change the return type of the existing `generate()`. The purpose is to make the input truncation (`num_ctx`) problem visible as a number.

## Scoring metrics

### Rule-based scoring (default, every run)

| Metric | Target items | Definition |
|---|---|---|
| `hit@k` (strict) | Answerable | 1 if any of the retrieved topK chunks belongs to an expected section `(rcept_no, source_file, section_order)` |
| `hit@k` (lenient) | Answerable | Also 1 if a section with the same `section_title` as the expected section is retrieved from another report of the same company. This is because the same sections repeat across annual/semiannual/quarterly reports. |
| `mrr` | Answerable | Reciprocal of the rank at which the expected section (strict) first appears. 0 if absent |
| `fact_recall` | Answerable | Fraction of `must_include` contained in the answer. Compared after removing whitespace and commas. |
| `false_refusal` | Answerable | Rate of answering with a refusal phrase when an answer exists |
| `correct_refusal` | Unanswerable | Rate of answering with a refusal phrase. Higher is better. |
| `unsupported_numbers` | All | Number of numbers in the answer that appear nowhere in the retrieved evidence text. A cheap signal for invented numbers. Numbers that appeared in the question, such as years, are excluded. |
| `prompt_tokens` | All (local only) | Number of input tokens Ollama actually read |

Refusal phrases are maintained as a list. Examples: "모릅니다", "알 수 없", "확인할 수 없", "찾을 수 없", "포함되어 있지 않", "정보가 없".

### Claude judging (optional, `--judge claude`)

For each item, provide the question, retrieved evidence, answer, and expected answer, and receive JSON.
- `faithfulness` (0–1): fraction of the answer's claims supported by the evidence. A direct measure of hallucination.
- `correct` (true/false): whether the answer matches the expected answer in meaning. For unanswerable items, whether it refused appropriately.
- `reason`: a one- or two-sentence rationale

If the answer provider is `claude` and the judge is also `claude`, print a warning, since it would be grading its own answers.

## Results file (`eval/runs/*.json`)

- **Run configuration:** provider, topK, chat · embedding model names, scoring method, gold dataset file hash, git commit, run time
- **Index state:** for each company in the gold dataset, the chunk count and the most recent receipt date. This is to check whether a change in retrieval scores with the same gold dataset is due to index growth (designer's call).
- **Per-item results:** question, retrieved chunks (section key · title · similarity score), answer, each metric value, Claude judging result, errors
- **Overall metrics:** mean of each metric and its denominator (number of target items)

The terminal summary table prints each metric's value and denominator. Below the overall values, it also prints values per disclosure type (`pblntf_ty`). Since items are allocated by type, this is meant to show differences like "it gets results questions right but misses decision questions" (designer's call).

## Comparison (`compare`)

- Shows the overall metrics of the two results files side by side with their differences.
- Matches items by `id` and lists items that improved and items that regressed. The criteria are `hit@k` (strict), `fact_recall`, the refusal verdict, and (if present) Claude `correct`.
- Warns if the two runs' gold dataset hashes differ. If the index state (chunk count, latest receipt date) differs, shows that difference too.

## File layout

```
app/eval/                 # evaluation package (python -m app.eval)
  __main__.py             # generate / accept / run / compare subcommands
  dataset.py              # gold dataset · candidates YAML read/write, format validation
  generate.py             # chunk sampling + Claude question generation
  runner.py               # item execution (retrieval → answer → scoring)
  metrics.py              # rule-based scoring (pure functions)
  judge.py                # Claude judging
  compare.py              # compare two runs
eval/
  dataset.yaml            # finalized gold dataset (committed)
  candidates.yaml         # candidates awaiting review (committed)
  runs/                   # run results (.gitignore)
tests/test_eval_*.py      # unit tests for rule-based scoring, dataset parsing, comparison logic
```

- Add `pyyaml` to the dependencies for YAML handling.
- Unit tests run without an LLM or Neo4j. Scoring and comparison are written as pure functions.

## Left to the builder

- Exact wording of the generation and judging prompts
- Details of number extraction and normalization rules (e.g., "1,234억", "12.5%", "3조")
- Details of the terminal summary table format and the results file naming convention
- Initial contents of the refusal phrase list

## First tasks (definition of done)

1. Generate 30 candidates for Samsung Electronics with the default allocation, and have the user review them and put 20 or more into the gold dataset. The user writes 5–10 unanswerable questions by hand.
2. Run the first baseline with `--provider local --top-k 6` and save the results file.
3. Run once more with the same settings (temperature 0, same seed) and run `compare`. Retrieval metrics must be identical. If answer metrics changed on more than 10% of items, find the cause before adopting this result as the baseline.
