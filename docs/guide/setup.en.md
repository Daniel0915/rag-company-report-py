# Installation and Running

[한국어 버전](setup.md)

```mermaid
flowchart LR
    prep["Prerequisites<br/>uv · Docker Neo4j · Ollama bge-m3 · .env"]
    prep --> server["Start the server"]
    server --> collect["Collect disclosures and news"]
    collect --> chat["Select a company and ask questions"]
```

## 1) Prerequisites

| What | Why it is needed | Command |
| --- | --- | --- |
| Python 3.11 or later and [uv](https://docs.astral.sh/uv/) | Sets up the Python environment and packages | `uv sync` |
| Docker and Neo4j | Stores vectors and graphs for disclosures and news | Docker commands below |
| Ollama `bge-m3` | Embeds documents and questions | Start with `ollama serve`, then run `ollama pull bge-m3` in another terminal |
| `.env` | Holds API keys such as DeepSeek and DART. Do not commit it | `cp .env.example .env`, then fill it in |
| Node.js and npm | Needed to rebuild the frontend | `npm ci` in `frontend/` |

### Running Neo4j

```bash
docker volume create company-report-neo4j-data
docker volume create company-report-neo4j-logs

docker run -d --name company-report-neo4j \
  --restart unless-stopped \
  --tmpfs /var/lib/neo4j/run \
  -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/companyreport \
  -v company-report-neo4j-data:/data \
  -v company-report-neo4j-logs:/logs \
  neo4j:5.15
```

- `-v` stores data and logs in named volumes. If you recreate the container with the same volumes, the index is preserved.
- `--tmpfs` temporarily holds the PID file that is only needed while running. This prevents Neo4j from failing to start because of a stale PID file when the container is restarted.

## 2) Running

Run from the repository root. The default port is 8080. If you need automatic reloading during development, add `--reload` to the Uvicorn command.

```bash
uv run python -m app.main
# To specify the port explicitly
uv run uvicorn app.main:app --port 8080
```

| Page | URL |
| --- | --- |
| Chat | `http://localhost:8080/` |
| Admin | `http://localhost:8080/admin.html` |
| Swagger UI | `http://localhost:8080/docs` |

Run the tests after installing the development dependencies.

```bash
uv sync --extra dev
uv run pytest
```

The frontend source is in `frontend/`. Building it clears the existing `static/` and generates new files. FastAPI serves the files in `static/`.

```bash
cd frontend
npm ci
npm run build
```

The frontend source was taken from commit `21e0509` of the original project. [rag-company-report](https://github.com/Daniel0915/rag-company-report)

## 3) Usage

1. On the admin page, click **최신 공시 가져오기** (Fetch latest disclosures). This refreshes disclosures for every company on the watchlist. If you plan to set up the weekly batch, complete the initial collection described below first.
2. Click **최신 뉴스 가져오기** (Fetch latest news) to index news for the watchlist companies.
3. Go to the chat page and select the company you want to ask about. The chat page always answers with the DeepSeek agent.
4. Ask a question such as “사업의 개요를 알려줘” (“Give me an overview of the business”). If there is prior conversation, it is used to interpret follow-up questions.
5. Check the evidence under **출처 (공시·뉴스)** (Sources (disclosures · news)) at the bottom of the answer. News items show a link to the original article.
6. On the admin page, upload PDFs or inspect indexed chunks and equity disclosure relationships.

## 4) Disclosure Collection (All Types + Weekly Batch)

The batch collects DART disclosure types A–J for watchlist companies. The disclosure button on the admin page uses the same range as `update` with no dates specified.

### First Run

```mermaid
flowchart LR
    ledger["import-ledger<br/>if an existing ledger is available"]
    ledger --> backfill["backfill<br/>about 8 hours on M1 · caffeinate"]
    backfill --> status["status<br/>check collection status"]
    status --> install["Register with launchd"]
```

```bash
# If you have a ledger from the existing Spring project
uv run python -m app.ingest import-ledger ../rag-company-report/data/company-report-index.json

caffeinate -i uv run python -m app.ingest backfill
uv run python -m app.ingest status
scripts/launchd/install.sh
```

If you share Neo4j with the existing Spring project, import the index ledger first. After the first full collection finishes, use the disclosure button on the admin page or register the weekly batch. A `backfill` with a narrowed scope does not update the last success date.

| `backfill` option | How to specify | Default scope |
| --- | --- | --- |
| `--since YYYY-MM-DD` | Collection start date | 2 years ago |
| `--corp CODE [CODE ...]` | Company codes separated by spaces | Entire watchlist |
| `--types A,B,...` | Disclosure types separated by commas | All of A–J |

### Weekly Run

```mermaid
flowchart LR
    schedule["Every Saturday 07:10<br/>macOS launchd"] --> update["update<br/>refresh disclosures"]
    update --> outcome{"Run result"}
    outcome -->|"Completed successfully"| quiet["Exit without notification"]
    outcome -->|"Failed · partially failed"| alert["Banner and error alert"]
    alert --> log["Open errors.log"]
```

`update` queries from 7 days before the last success date through today. If there is no success record, it queries the last 2 years. To refresh manually, run `uv run python -m app.ingest update`.

| Prerequisite for automatic runs | What to check |
| --- | --- |
| macOS login | The logged-in user's launchd runs the batch. If the Mac is asleep, it runs after waking |
| Missed schedules | If the Mac was off, the next run queries the missed period based on the last success date |
| Python environment | launchd uses the repository's `.venv/bin/python`. Prepare the environment with `uv sync` at the root |
| Neo4j | Docker Desktop must be running. For container auto-start and restart options, follow the Docker command above |
| Ollama and DART | `bge-m3` must be available in Ollama. The batch checks embedding and DART access at startup |

If an older container is missing `--tmpfs`, recreate the container and attach the volumes with the same names. This mount cannot be added with `docker update`.

- Preview the settings to be registered: `scripts/launchd/install.sh --dry-run`
- Unregister the weekly batch: `scripts/launchd/uninstall.sh`

| Logs · status | Location or command |
| --- | --- |
| Daily run log | `logs/ingest/YYYY-MM-DD.log` |
| Daily warnings · errors | `logs/ingest/YYYY-MM-DD.errors.log`. Can be opened from the alert |
| launchd output | `logs/ingest/launchd.log` |
| Collection status | `data/ingest-state.json` |
| Run lock | `data/ingest.lock` |
| Disclosure index ledger | `data/company-report-index.json` |
| Status query | `uv run python -m app.ingest status`. Shows the last run time and success date, the number of items awaiting retry, and the list of aborted items |

Daily logs are kept for 30 days. The DART API key is masked in logs and notifications.

## 5) Building the Company Relationship Graph

After disclosure collection finishes, extract inter-company investment and affiliate relationships from the tables in annual business reports. Run this manually, separately from the weekly batch.

```bash
uv run python -m app.ingest extract-graph --dry-run   # Check extraction and validation results only, without writing to Neo4j
uv run python -m app.ingest extract-graph             # Extract and save for the entire watchlist
uv run python -m app.eval kg-score                    # Compare against the ground truth
```

| Option | Behavior |
| --- | --- |
| `--corp CODE [CODE ...]` | Extracts only the specified companies. The default is the entire watchlist |
| `--dry-run` | Does not write to Neo4j |
| `--out PATH` | Location of the run result JSON. The default is `logs/kg/<timestamp>.json` |

The extraction method and validation rules are described in [Company Relationship Extraction](rag.en.md#extracting-company-relationships).
