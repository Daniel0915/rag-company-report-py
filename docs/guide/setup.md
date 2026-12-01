# 설치와 실행

```mermaid
flowchart LR
    prep["사전 준비<br/>uv · Docker Neo4j · Ollama bge-m3 · .env"]
    prep --> server["서버 실행"]
    server --> collect["공시·뉴스 수집"]
    collect --> chat["기업을 선택하고 질문"]
```

## 1) 사전 준비

| 무엇 | 왜 필요한가 | 명령 |
| --- | --- | --- |
| Python 3.11 이상과 [uv](https://docs.astral.sh/uv/) | Python 환경과 패키지를 준비합니다 | `uv sync` |
| Docker와 Neo4j | 공시·뉴스의 벡터와 그래프를 저장합니다 | 아래 Docker 명령 |
| Ollama `bge-m3` | 문서와 질문을 임베딩합니다 | `ollama serve`로 실행하고 다른 터미널에서 `ollama pull bge-m3` |
| `.env` | DeepSeek·DART 등 API 키를 넣습니다. 커밋하지 않습니다 | `cp .env.example .env` 후 채우기 |
| Node.js와 npm | 화면을 다시 빌드할 때 필요합니다 | `frontend/`에서 `npm ci` |

### Neo4j 실행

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

- `-v`는 데이터와 로그를 이름 있는 볼륨에 저장합니다. 컨테이너를 다시 만들어도 같은 볼륨을 쓰면 색인이 유지됩니다.
- `--tmpfs`는 실행 중에만 필요한 PID 파일을 임시로 보관합니다. 컨테이너를 다시 켤 때 이전 PID 파일 때문에 Neo4j 시작이 실패하는 일을 막습니다.

## 2) 실행

저장소 루트에서 실행합니다. 기본 포트는 8080입니다. 개발 중 자동 재시작이 필요하면 Uvicorn 명령에 `--reload`를 붙입니다.

```bash
uv run python -m app.main
# 포트를 직접 지정할 때
uv run uvicorn app.main:app --port 8080
```

| 화면 | 주소 |
| --- | --- |
| 채팅 | `http://localhost:8080/` |
| 관리자 | `http://localhost:8080/admin.html` |
| Swagger UI | `http://localhost:8080/docs` |

테스트는 개발 의존성을 설치한 뒤 실행합니다.

```bash
uv sync --extra dev
uv run pytest
```

화면 원본은 `frontend/`에 있습니다. 빌드하면 기존 `static/`을 비우고 새 파일을 생성합니다. FastAPI는 `static/`의 파일을 제공합니다.

```bash
cd frontend
npm ci
npm run build
```

화면 원본은 기존 프로젝트의 `21e0509` 커밋에서 가져왔습니다. [rag-company-report](https://github.com/Daniel0915/rag-company-report)

## 3) 사용 순서

1. 관리자 화면에서 **최신 공시 가져오기**를 누릅니다. 워치리스트 전체 기업의 공시를 갱신합니다. 주간 배치를 설정할 경우 아래의 첫 수집을 먼저 마칩니다.
2. **최신 뉴스 가져오기**를 눌러 워치리스트 기업의 뉴스를 색인합니다.
3. 채팅 화면으로 이동해 질문할 기업을 선택합니다. 채팅 화면에서는 항상 DeepSeek 에이전트가 답합니다.
4. “사업의 개요를 알려줘”처럼 질문합니다. 이전 대화가 있으면 후속 질문을 해석하는 데 반영합니다.
5. 답변 하단의 **출처 (공시·뉴스)**에서 근거를 확인합니다. 뉴스에는 원문 링크가 표시됩니다.
6. 관리자 화면에서 PDF를 올리거나 색인된 청크와 지분공시 관계를 확인합니다.

## 4) 공시 수집 (전체 유형 + 주간 배치)

배치는 워치리스트 기업의 DART 공시 유형 A~J를 수집합니다. 관리자 화면의 공시 버튼도 날짜를 생략한 `update`와 같은 범위를 씁니다.

### 처음 실행

```mermaid
flowchart LR
    ledger["import-ledger<br/>기존 장부가 있을 때"]
    ledger --> backfill["backfill<br/>M1 기준 약 8시간 · caffeinate"]
    backfill --> status["status<br/>수집 상태 확인"]
    status --> install["launchd 등록"]
```

```bash
# 기존 Spring 프로젝트의 장부가 있을 때
uv run python -m app.ingest import-ledger ../rag-company-report/data/company-report-index.json

caffeinate -i uv run python -m app.ingest backfill
uv run python -m app.ingest status
scripts/launchd/install.sh
```

기존 Spring 프로젝트와 Neo4j를 공유한다면 먼저 색인 장부를 가져옵니다. 첫 전체 수집을 마친 뒤 관리자 화면의 공시 버튼을 쓰거나 주간 배치를 등록합니다. 범위를 좁힌 `backfill`은 마지막 성공일을 갱신하지 않습니다.

| `backfill` 옵션 | 지정 방식 | 기본 범위 |
| --- | --- | --- |
| `--since YYYY-MM-DD` | 수집 시작일 | 2년 전 |
| `--corp CODE [CODE ...]` | 기업 코드를 공백으로 구분 | 워치리스트 전체 |
| `--types A,B,...` | 공시 유형을 쉼표로 구분 | A~J 전체 |

### 매주 실행

```mermaid
flowchart LR
    schedule["매주 토요일 07:10<br/>macOS launchd"] --> update["update<br/>공시 갱신"]
    update --> outcome{"실행 결과"}
    outcome -->|"정상 완료"| quiet["알림 없이 종료"]
    outcome -->|"실패·일부 실패"| alert["배너와 오류 알림창"]
    alert --> log["errors.log 열기"]
```

`update`는 마지막 성공일 7일 전부터 오늘까지 조회합니다. 성공 기록이 없으면 최근 2년을 조회합니다. 수동 갱신은 `uv run python -m app.ingest update`로 실행합니다.

| 자동 실행 전제 조건 | 확인할 내용 |
| --- | --- |
| macOS 로그인 | 로그인한 사용자의 launchd가 배치를 실행합니다. 잠자기 중이면 깨어난 뒤 실행합니다 |
| 놓친 일정 | Mac이 꺼져 있었다면 다음 실행에서 마지막 성공일을 기준으로 누락 기간을 조회합니다 |
| Python 환경 | launchd가 저장소의 `.venv/bin/python`을 사용합니다. 루트에서 `uv sync`로 환경을 준비합니다 |
| Neo4j | Docker Desktop이 실행 중이어야 합니다. 컨테이너 자동 시작과 재시작용 옵션은 위 Docker 명령을 따릅니다 |
| Ollama와 DART | Ollama에서 `bge-m3`를 사용할 수 있어야 합니다. 배치는 시작할 때 임베딩과 DART 조회를 확인합니다 |

예전 컨테이너에 `--tmpfs`가 빠져 있다면 같은 이름의 볼륨을 연결해 컨테이너를 다시 만듭니다. `docker update`로는 이 마운트를 추가할 수 없습니다.

- 등록할 설정 미리 보기 `scripts/launchd/install.sh --dry-run`
- 주간 배치 해제 `scripts/launchd/uninstall.sh`

| 로그·상태 | 위치 또는 명령 |
| --- | --- |
| 일별 실행 로그 | `logs/ingest/YYYY-MM-DD.log` |
| 일별 경고·오류 | `logs/ingest/YYYY-MM-DD.errors.log`. 알림창에서 열 수 있습니다 |
| launchd 출력 | `logs/ingest/launchd.log` |
| 수집 상태 | `data/ingest-state.json` |
| 실행 잠금 | `data/ingest.lock` |
| 공시 색인 장부 | `data/company-report-index.json` |
| 상태 조회 | `uv run python -m app.ingest status`. 마지막 실행 시각과 성공일, 재시도 대기 건수와 중단 목록을 확인합니다 |

일별 로그는 30일간 보관합니다. 로그와 알림에서 DART API 키를 가립니다.

## 5) 기업 관계 그래프 만들기

공시 수집을 마친 뒤 사업보고서 표에서 기업 간 출자·계열 관계를 뽑습니다. 주간 배치와 따로 손으로 실행합니다.

```bash
uv run python -m app.ingest extract-graph --dry-run   # Neo4j에 쓰지 않고 추출·검증 결과만 확인
uv run python -m app.ingest extract-graph             # 워치리스트 전체 추출·저장
uv run python -m app.eval kg-score                    # 정답과 비교
```

| 옵션 | 동작 |
| --- | --- |
| `--corp CODE [CODE ...]` | 지정한 기업만 추출합니다. 기본은 워치리스트 전체입니다 |
| `--dry-run` | Neo4j에 쓰지 않습니다 |
| `--out PATH` | 실행 결과 JSON 위치입니다. 기본은 `logs/kg/<시각>.json`입니다 |

추출 방식과 검증 규칙은 [기업 관계 추출](rag.md#기업-관계-추출)에 있습니다.
