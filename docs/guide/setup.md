# 설치와 실행

README에서 옮겨 온 실행 안내입니다. 사전 준비, 서버 실행, 사용 순서, 공시 수집(주간 배치)을 다룹니다.

## 1) 사전 준비

**Python 3.11 이상**과 가상환경:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

**Ollama** (로컬에서 실행 중이어야 함):

```bash
ollama serve
ollama pull qwen2.5:3b
ollama pull bge-m3
```

**Neo4j** (Docker 예시, 벡터 인덱스를 지원하는 5.x 이상):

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

`-v`로 이름 있는 볼륨을 지정해야 `docker rm`으로 컨테이너를 지웠다가 같은 명령으로
다시 만들어도 색인된 데이터가 그대로 유지됩니다(볼륨을 안 붙이면 컨테이너 삭제 시
데이터도 함께 사라집니다). `--tmpfs /var/lib/neo4j/run`이 없으면 컨테이너를 멈췄다
다시 켤 때 "Neo4j is already running (pid:7)"가 나며 기동에 실패합니다.

**환경변수(`.env`)**: 설정은 [app/config.py](../../app/config.py)에 기본값이 있고, 프로젝트
루트의 `.env` 파일이나 환경변수로 덮어씁니다. `.env`는 `.gitignore`에 포함되어 있어
커밋되지 않습니다.

```bash
cp .env.example .env
```

- `DART_API_KEY` (필수): [DART Open API](https://opendart.fss.or.kr)에서 발급
- `NEO4J_URI` / `NEO4J_USERNAME` / `NEO4J_PASSWORD`, `OLLAMA_BASE_URL` /
  `OLLAMA_CHAT_MODEL` / `OLLAMA_EMBEDDING_MODEL`: 기본값과 다를 때만 수정

**Claude CLI (선택)**: 채팅에서 "Claude" 모델을 쓰려면 이 머신에 [Claude
Code CLI](https://claude.com/claude-code)가 설치되어 있고 `claude` 명령이
PATH에 잡혀 있어야 하며, `claude login`으로 claude.ai 계정에 로그인되어 있어야
합니다. 백엔드가 API 키 없이 `claude -p` 서브프로세스를 그대로 호출하는 방식이라
별도 키 설정은 필요 없습니다. CLI가 없거나 로그인이 안 되어 있으면 Claude 옵션
선택 시 에러가 납니다.

## 2) 실행

```bash
source .venv/bin/activate
uvicorn app.main:app --port 8080
```

`http://localhost:8080`에서 앱 전체(백엔드 + `static/`의 프론트엔드)가 뜹니다.
관리자 페이지는 `http://localhost:8080/admin.html`, API 문서(Swagger UI)는
`http://localhost:8080/docs`. 8080이 이미 쓰이고 있으면 `--port`만 바꾸면 됩니다.
코드를 고치면서 띄우려면 `--reload`를 붙입니다.

테스트:

```bash
pytest
```

화면 원본(Vue 3 + Vite)은 이 저장소의 `frontend/`에 있습니다. 2026-11-29에 원 프로젝트
([rag-company-report](https://github.com/Daniel0915/rag-company-report))의 `frontend/`
(커밋 `21e0509`)를 옮겨 왔고, 이제 원 프로젝트 쪽은 이 서버의 원본이 아닙니다. 빌드하면
결과물이 `static/`에 바로 생기고, 서버는 그 파일을 그대로 서빙합니다. 빌드 결과도 커밋합니다.

```bash
cd frontend
npm ci
npm run build   # 결과물이 ../static 으로 출력됨 (static/을 비우고 새로 씀)
```

## 3) 사용 순서

1. 기업 선택 후 "최신 공시 가져오기"로 최근 2년치 공시(정기공시 + 지분공시) 색인
2. 관리자 페이지(`/admin.html`)에서 "최신 뉴스 가져오기"로 워치리스트 기업의 최신
   뉴스도 함께 색인 (`POST /api/admin/news/fetch`)
3. 채팅 화면은 DeepSeek 에이전트(도구 사용)로 고정되어 있습니다. 로컬·Claude·기본 방식은 API(`provider`, `agent`)로 쓸 수 있습니다
4. 궁금한 내용 질문 (예: "사업의 개요 알려줘", "최근 관련 뉴스 알려줘") — 이전 대화가
   있으면 자동으로 참고됨
5. 답변 하단의 "출처 (공시·뉴스)"에서 근거가 된 보고서/기사 확인 — 뉴스는 "뉴스" 태그와
   함께 원문 링크가 표시됨
6. 관리자 페이지에서 PDF 직접 업로드, 색인된 청크 조회(유형을 "뉴스"로 필터링하면
   기사 목록만 확인 가능), 지분공시 제출인/관련기업 그래프 탐색 가능

화면 대신 API로 바로 호출하려면 `http://localhost:8080/docs`에서 각 엔드포인트를
실행해 볼 수 있습니다.

## 4) 공시 수집 (전체 유형 + 주간 배치)

공시는 DART 전체 유형(A~J)을 수집합니다. 수집은 `python -m app.ingest` CLI가 맡고,
매주 토요일 07:10에 macOS launchd가 `update`를 자동 실행합니다. 실패하거나 일부만
성공하면 macOS 배너 알림과 함께 오류 내용이 담긴 알림창이 뜨고, 정상 종료 때는 알림이 없습니다.
알림창의 "오류 로그 열기"를 누르면 그날의 `logs/ingest/YYYY-MM-DD.errors.log`(경고 이상만
모은 로그)가 열립니다. DART API 키는 로그와 알림에서 `***`로 가려집니다.

**처음 실행 순서**

```bash
source .venv/bin/activate

# 1. 기존 Spring 프로젝트의 색인 장부를 가져옵니다(이미 색인한 공시를 건너뛰기 위함)
python -m app.ingest import-ledger ../rag-company-report/data/company-report-index.json

# 2. 전체 기간 backfill. M1 기준 약 8시간 걸리니 밤사이에 돌리고,
#    잠자기 모드로 멈추지 않게 caffeinate를 씁니다.
caffeinate -i python -m app.ingest backfill

# 3. 결과 확인
python -m app.ingest status

# 4. 주간 수집 등록 (매주 토요일 07:10)
scripts/launchd/install.sh
```

첫 전체 backfill을 끝낸 뒤에 UI의 "최신 공시 가져오기"를 누르거나 launchd를 설치하세요.
옵션 없는 `backfill`만 마지막 성공일을 기록해, 이후 갱신이 2년치를 다시 훑지 않습니다.

`backfill`은 `--since YYYY-MM-DD`, `--corp CODE [CODE ...]`(공백으로 여러 개), `--types A,B,...`로
범위를 좁힐 수 있습니다. 등록을 풀려면 `scripts/launchd/uninstall.sh`, 설치될 plist만
미리 보려면 `scripts/launchd/install.sh --dry-run`.

**자동 실행 전제 조건**: Mac이 잠자고 있었으면 깨어난 뒤 실행되고, 꺼져 있었으면
다음 주 실행 때 조회 기간이 넓어져 메워집니다. 다만 수집이 돌려면 아래가 떠 있어야
하므로 Docker Desktop과 Ollama를 로그인할 때 자동 실행되도록 설정하고, Neo4j
컨테이너도 Docker와 함께 켜지게 합니다. 위 `docker run`에 `--restart unless-stopped`와
`--tmpfs /var/lib/neo4j/run`이 들어 있어야 하는데, 예전 명령으로 만든 컨테이너라면
다시 만듭니다. `docker update`로는 tmpfs 마운트를 추가할 수 없습니다. 이름 있는
볼륨에 데이터가 있어 지워도 색인은 유지됩니다.

```bash
docker stop company-report-neo4j && docker rm company-report-neo4j
# 위 Neo4j `docker run` 명령을 다시 실행
```

기존 컨테이너로는 멈췄다 켠 뒤 "Neo4j is already running (pid:7)"가 나면서 기동에
실패할 수 있습니다.

**로그와 상태**

- 실행 로그: `logs/ingest/YYYY-MM-DD.log` (30일 보관), launchd 출력은 `logs/ingest/launchd.log`
- 상태 파일: `data/ingest-state.json`, 실행 잠금: `data/ingest.lock`, 색인 장부: `data/company-report-index.json`
- 현재 상태(마지막 실행 시각, 마지막 성공일, 재시도 대기 건수, 재시도 중단 목록): `python -m app.ingest status`
