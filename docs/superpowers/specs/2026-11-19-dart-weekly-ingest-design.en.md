# DART All-Type Collection + Weekly Automatic Collection Design

[한국어 버전](2026-11-19-dart-weekly-ingest-design.md)

Date: 2026-11-19 · Target repository: `rag-company-report-py`

## Why build this

The goal is for the chatbot to **answer accurately about the latest earnings and major decisions**. Right now we collect only periodic disclosures (A) and equity disclosures (D), and new disclosures come in only when an administrator presses a button.

- **Latest earnings:** We need the "영업(잠정)실적" (preliminary operating results) filings in exchange disclosures (I), which come out about a month before the quarterly reports (A).
- **Major decisions:** We need major-event reports (B: decisions on treasury stock, paid-in capital increases, mergers) and exchange disclosures (I: fair disclosures). Issuance disclosures (C) and other disclosures (E) are their follow-up documents.

This work is the first of three phases.
1. **Collection expansion + weekly automatic collection** (this document)
2. RAG answer evaluation (`2026-11-19-rag-eval-design.md`, in design)
3. Retrieval improvement: prioritize recent disclosures, prioritize disclosure types by question kind

Collection comes first because both the evaluation questions and the retrieval improvements need this data.

## Goals, non-goals, anti-goals

**Goals**
1. Collect DART disclosures of all types A–J for the 22 watchlist companies and add them to the existing per-company vector index and the disclosure graph.
2. Fill in the last 2 years once at the start (backfill), then automatically collect only new disclosures **every Saturday at 07:10** (user decision).
3. Skip already-indexed disclosures **before downloading**.
4. If a run fails or some disclosures fail, send a macOS notification. Record details in a per-day log.

**Non-goals**
- Changing the retrieval approach (recency-first, type-first). That is phase 3 work.
- Automatic news collection. News is still collected via the admin button, as now.
- Cloud deployment, cloud DB.
- Collecting from DART structured APIs (financial information, etc.).

**Anti-goals** (outcomes we treat as failure even if things run)
- Re-ingesting existing disclosures so that **chunks are duplicated**
- Failing silently without any notification
- Breaking the behavior of the existing chat or admin APIs
- Re-downloading already-fetched disclosures every time and wasting the DART daily call quota

## Current state (verified 2026-11-19)

- `DISCLOSURE_TYPES = ["A", "D"]` (`app/services/company_report_index.py:27`)
- Processing order for one disclosure: record `Report` in the graph → download the original zip → compare each file's MD5 hash with the ledger file (`data/company-report-index.json`) → chunk and embed only changed files → save the ledger file. **Downloads happen every time**, even for existing disclosures.
- **This repository's `data/` does not have that ledger file.** The current Neo4j data was loaded by the Spring project, and the ledger file exists only at `../rag-company-report/data/company-report-index.json` (4,925 entries, same format). Neo4j has 4,922 `Report` nodes. Running collection without the ledger file would re-ingest every disclosure and duplicate the chunks.
- `/api/company-report/index` uses only an in-process `threading.Lock`. It cannot prevent the batch process and the API server from indexing at the same time.
- Disclosure counts for 22 companies × last 2 years:

  | Type | A | B | C | D | E | F | G | H | I | J |
  |---|---|---|---|---|---|---|---|---|---|---|
  | Count | 206 | 214 | 343 | 6,693 | 255 | 0 | 0 | 0 | 2,792 | 746 |

- We downloaded a few original documents of each of types B, C, E, I, J and read them with the existing `DartXmlDocumentReader`. All parsed without errors into 1–9 sections and 2–14 chunks.
- On this Mac (M1), bge-m3 embedding runs at about 3.7 chunks per second. We estimate about 110,000 new chunks, so the backfill will take about 8 hours. Most of that is periodic disclosures for the 14 new companies.

## Who collects

**Disclosure collection happens only in this Python project** (user decision). The original Spring project (`../rag-company-report`) uses the same Neo4j, but it keeps its own ledger file, so collecting from it would duplicate chunks. The Spring ledger file is therefore used only for a one-time import at the start, and the Spring app's collection feature is no longer used. Note this in the README's "Notes" section.

## Approach

| Decision | Options considered | Choice and rationale |
|---|---|---|
| What runs it | **A. macOS launchd** / B. Claude Code session scheduling / C. Claude cloud scheduling + cloud DB | **A** (user choice). Collection needs no LLM. B runs only while a session is open, disappears after 7 days, and uses subscription usage on every run. C cannot reach this Mac's `localhost` Neo4j and Ollama from the cloud, so it would require migrating the DB. |
| Deciding whether a disclosure is already fetched | Original-file hash comparison (current approach) / **skip before download using receipt-number records** | **Receipt-number records**. This follows from the user's requirement ("no need to collect if the data is already there") and the DART call quota. Corrected disclosures come out with a new receipt number, so they are not missed. |
| Notification | **macOS notification + log file** / email or Slack | **macOS notification**. Needs no separate account or key. No notification on days when everything succeeds. |

## Design

### Collection commands

```bash
python -m app.ingest backfill [--since 2024-11-19] [--corp 00126380 ...] [--types A,B,...]
python -m app.ingest update
python -m app.ingest status      # print last run result and number of pending failed disclosures
```

- `backfill`: Collects all disclosures in the period (default: from 2 years ago to today). Run once manually at the start. If interrupted, running it again resumes where it left off.
- `update`: launchd runs it every Saturday. The query period is **from 7 days before the last successful run date to today** (usually about 2 weeks). If the Mac was off for a while, the period widens automatically by that much. The 7-day overlap is there so we don't miss disclosures that show up late in the receipt-date-based list (designer's judgment).
- `--corp` and `--types` narrow the scope. The default is the 22 watchlist companies × all types A–J. F, G, H currently have 0 entries, but list queries are cheap, so they stay included.
- The existing `/api/company-report/index` endpoint is called by the "최신 공시 가져오기" ("Fetch latest disclosures") button in the UI (`frontend/src/api.ts:95`, original project). It uses the same service, the same skip rule, and the same lock and state file (designer's judgment).
  - Without a period, it behaves exactly like `update`. The current "last 2 years" default is removed, so that pressing the button doesn't turn into a multi-hour request.
  - With a period, it behaves like `backfill` for that period.
  - The response format does not change.

### Skipping already-fetched disclosures

- Reuse the existing ledger file (`data/company-report-index.json`, keys `receipt-number/filename`). **If even one file key exists for a receipt number, skip that disclosure without downloading it.**
- Disclosures that were downloaded but produced 0 chunks (empty documents) are also recorded in the ledger file with an empty chunk list, so they are not re-downloaded every time. Currently, the ledger file is not saved when there are 0 chunks.
- The graph `Report` record (`record_disclosure`) uses `MERGE`, so it gives the same result no matter how many times it runs. Skipped disclosures still get the graph record as they do now (designer's judgment: the call is cheap and fills gaps in the graph).
- **One-time migration:** If this repository's `data/` has no ledger file and the Spring project has one, import it with `python -m app.ingest import-ledger ../rag-company-report/data/company-report-index.json`. After importing, print a comparison of the number of receipt numbers in the ledger file and the number of distinct receipt numbers among Neo4j disclosure chunks. Collection commands **refuse to run** if the ledger file is empty but Neo4j has disclosure chunks, and point to the migration command. This structurally prevents duplicate loading.
  - Verified 2026-11-19: all 78,348 chunk IDs in the Spring ledger file exist in Neo4j, and there are no disclosure chunks missing from the ledger file.
  - News chunks (`doc_type=NEWS`) also have `metadata.rcept_no` (702 of them). Exclude news chunks from the comparison and the refusal condition above.
- **Re-read the ledger file after acquiring the lock.** The API server reads it once at startup and overwrites the whole file when saving. So that the server doesn't overwrite entries added by the batch, re-read the file right after acquiring the lock for each indexing job.

### Corrected disclosures

When a corrected disclosure such as `[기재정정]` comes out, both the original and the corrected version remain searchable. The chatbot might then quote pre-correction figures. In this phase, **we do not delete the original; we only record the relationship** (designer's judgment).
- When processing a corrected disclosure (`report_nm` starts with a bracketed prefix such as `[기재정정]`), find an earlier disclosure from the same company whose name matches after stripping the prefix, and record `(correction:Report)-[:CORRECTS]->(original:Report)` in the graph. If no original is found, skip only that record.
- Add `metadata.corrects_rcept_no` to the corrected version's chunks.
- Excluding original chunks from retrieval or prioritizing corrected versions is handled in phase 3 (retrieval improvement) using this record. Deletion is hard to undo, and a corrected version sometimes contains only part of the original.

### Failure handling and state file

- The state file `data/ingest-state.json` holds: last run time, last successful run date, and the list of failed disclosures to retry (receipt number, company, type, error summary, attempt count).
- A single disclosure failing does not stop the run. Failed disclosures are not added to the ledger file; they go into the retry list in the state file. The next `update` retries this list first, regardless of the query period. A disclosure that has failed 5 times stops being retried and is shown in notifications and `status`.
- **Pre-run checks:** Verify the Neo4j connection, the Ollama embedding model's response, and the DART key's validity (one list query). If any check fails, do nothing, show a failure notification, and exit.
- **DART daily call quota exceeded:** If the DART response status indicates the quota is exceeded, stop immediately, carry the remaining work over to the next run, and show a notification. Confirm the exact quota and status code in the DART developer guide during implementation.
- To prevent two runs at the same time, use a file lock at `data/ingest.lock`. The batch and `/api/company-report/index` share the same lock. If the lock can't be acquired, the batch logs "이미 실행 중" ("already running") and exits, and the API returns 409.

### Notifications and logs

| Situation | macOS notification |
|---|---|
| Pre-run check failure, DART quota exceeded, unexpected exception | "공시 수집 실패: <원인 한 줄>" ("Disclosure collection failed: <one-line cause>") |
| Some disclosures failed | "공시 수집 완료: 신규 N건, 실패 M건" ("Disclosure collection done: N new, M failed") |
| All succeeded | No notification |

- Notifications are shown with `osascript -e 'display notification ...'`. Failing to show a notification does not affect the collection result.
- Logs go to `logs/ingest/YYYY-MM-DD.log`. Contents: check results, query counts by company and type, per-disclosure results (new / skipped / failed, with chunk counts), and elapsed time. Logs older than 30 days are deleted. Add `logs/` to `.gitignore`.

### launchd configuration

- User LaunchAgent: `~/Library/LaunchAgents/com.daniel0915.rag-company-report.ingest.plist`
- **Every Saturday at 07:10**, run `.venv/bin/python -m app.ingest update` in the project folder (user decision). If the Mac was asleep, it runs after waking; if it was off, the next week's run fills the gap with a wider query period.
- The repository contains a plist template plus `scripts/launchd/install.sh` and `scripts/launchd/uninstall.sh`. The install script fills in the project path in the template and registers it with `launchctl`.
- Prerequisites (document in the README):
  - Configure Docker Desktop and Ollama to start automatically at login
  - Make the Neo4j container start with Docker: `docker update --restart unless-stopped company-report-neo4j`

### First-run sequence

1. `python -m app.ingest import-ledger ../rag-company-report/data/company-report-index.json`
2. Run `caffeinate -i python -m app.ingest backfill` overnight. It takes about 8 hours; `caffeinate` keeps sleep mode from stopping it.
3. Check the result with `python -m app.ingest status`.
4. Register weekly collection with `scripts/launchd/install.sh`.

## File layout

```
app/ingest/
  __main__.py          # backfill / update / status / import-ledger subcommands
  runner.py            # period calculation, retry-list handling, run summary
  state.py             # read/write ingest-state.json
  preflight.py         # Neo4j, Ollama, DART checks
  notify.py            # macOS notifications
  lock.py              # file lock
app/services/company_report_index.py   # expanded type list, receipt-number skip, empty-document records, scope arguments
app/routers/company_report.py          # shared file lock, 409 when lock fails
scripts/launchd/                       # plist template, install.sh, uninstall.sh
tests/test_ingest_*.py                 # period calculation, skipping, retries, state file, locking
```

Unit tests run without DART, Neo4j, or Ollama. The DART client and the vector store are swapped out for fakes.

## Left to the builder

- Log message format, notification wording details
- Fine-tuning the retry cap (5) and the overlap period (7 days)
- File lock implementation (`fcntl`, etc.)
- `status` output format

## Acceptance criteria

1. After importing the ledger file, running `backfill --corp 00126380` for Samsung Electronics alone skips disclosures already in the ledger file without downloading them. What gets newly ingested is B·C·E·I·J, plus A·D disclosures published after the last date in the existing data (2026-08-31). The difference in Samsung Electronics' chunk count before and after the run equals the number of newly ingested chunks (no duplicates).
2. Running the same command again yields 0 new.
3. Running `update` with Neo4j stopped shows a failure notification and changes nothing.
4. After the full `backfill` completes, all 22 companies have periodic disclosures.
5. On the first Saturday run after launchd registration, a log file is created and `status` shows the run record.
