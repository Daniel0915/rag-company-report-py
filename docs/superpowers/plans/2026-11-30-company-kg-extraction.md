# 공시 본문 기업 관계 그래프 추출 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 기업별 최신 사업보고서의 계열회사·타법인출자 표를 DeepSeek로 추출해 `OWNS`·`MEMBER_OF` 그래프를 만들고, 에이전트가 Text2Cypher로 관계 질문에 답하게 한다.

**Architecture:** 새 패키지 `app/kg/`가 섹션 찾기 → LLM 추출 → 원문 대조 검증 → Neo4j 저장을 맡는다. 실행은 `python -m app.ingest extract-graph`로 수동으로 한다. 추출 정확도를 `eval/kg_gold.yaml`로 채점해 합격선을 넘으면 그래프 스키마를 Text2Cypher 프롬프트와 에이전트 도구에 연결한다.

**Tech Stack:** Python 3.14, neo4j 드라이버, pydantic 2, openai SDK(DeepSeek 공식 API), tiktoken, pytest, PyYAML.

**Spec:** `docs/superpowers/specs/2026-11-30-company-kg-extraction-design.md`

## Global Constraints

- 브랜치는 `feat/company-kg`이다. 커밋 메시지는 한국어로 쓰고, 끝에 `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`를 붙인다.
- Anthropic API 키는 쓰지 않는다. 추출 LLM은 DeepSeek(`OpenAICompatClient`)이고, 채점은 `--judge claude`(로그인된 claude CLI)로 한다.
- 대상은 워치리스트 22개 기업이고, 기업마다 **최신 사업보고서 1건**만 쓴다.
- 섹션은 제목에 `계열회사 등에 관한 사항`, `계열회사 현황(상세)`, `타법인출자 현황(상세)`가 들어간 세 가지다.
- `OWNS`의 값은 타법인출자 표의 **기말** 수량·지분율(%)·장부가액(백만원)이다. 방향은 출자한 회사 → 출자받은 회사다.
- `MEMBER_OF`는 (회사, 기업집단) 쌍마다 하나만 두고, 출처를 `rcept_nos` 목록에 담는다.
- 검증 규칙은 네 가지다. 이름이 원문 셀과 일치해야 하고, 숫자가 그 행의 원문에 있어야 하고, 지분율이 0~100이어야 하고, 충돌하는 중복 행은 모두 버린다. 버린 행은 이유와 함께 남긴다.
- 합격선: 워치리스트 관계(OWNS 쌍, 같은 기업집단 쌍)의 정밀도 ≥ 0.95, 지분율 일치 ≥ 0.95. 미달이면 프롬프트를 고쳐 다시 추출하고, 3회 안에 못 맞추면 멈추고 보고한다.
- 회귀 기준: 기존 64문항 정답 수가 2문항 넘게 줄면 실패다.
- `MENTIONS` 관계, 서술형 본문 추출, 과거 보고서 시계열, 주간 자동 수집 연동은 만들지 않는다.
- 품질 변화와 평가 실행은 `docs/rag-quality-history.md`에 KST 시각과 함께 한 줄씩 기록한다.

## Review Focus

- 같은 회사가 보고서마다 `삼성전자㈜`, `삼성전자 주식회사`, `(주)삼성전자`로 다르게 적히는 경우 → 노드가 하나여야 한다. Task 2 `test_name_key_merges_corporate_suffix_forms`에서 확인한다.
- LLM이 `삼성`처럼 짧은 이름이나 원문 셀의 일부만 낸 경우 → 셀 전체와 일치하지 않으므로 버린다. Task 5 `test_partial_cell_name_is_dropped`에서 확인한다.
- 출력 상한에서 잘린 응답이나 깨진 JSON → 그 기업은 실패로 기록하고 **아무것도 쓰지 않는다**. Task 4 `test_truncated_response_raises`, Task 7 `test_failed_extraction_writes_nothing`에서 확인한다.
- 타법인출자 섹션이 없는 보고서 → 계열 관계만 쓰고 OWNS는 0건이다. Task 7 `test_missing_investment_section_still_writes_group`에서 확인한다.
- 다시 실행했을 때 한 회사가 계열에서 빠진 경우 → 그 보고서 출처만 빠지고, 다른 보고서가 뒷받침하는 관계는 남는다. Task 6 실DB 테스트 `test_rerun_removes_only_this_reports_support`에서 확인한다.

---

## File Structure

| 파일 | 책임 |
| --- | --- |
| `app/kg/__init__.py` | 빈 패키지 |
| `app/kg/names.py` | 이름 정규화(`name_key`), 워치리스트 별칭 매칭 |
| `app/kg/sections.py` | 보고서 섹션에서 세 섹션 고르기, 표 머리글을 반복하며 나누기 |
| `app/kg/extract.py` | 추출 결과 모델(pydantic), 프롬프트, LLM 호출 |
| `app/kg/validate.py` | 원문 대조 검증, 중복 행 처리 |
| `app/kg/store.py` | Neo4j 쓰기·정리, 최신 사업보고서 찾기, 채점용 조회 |
| `app/kg/pipeline.py` | 기업 1곳 실행(받기 → 추출 → 검증 → 저장), 실행 결과 |
| `app/kg/score.py` | 정답 파일 읽기와 채점 |
| `app/llm/openai_compat.py` | `complete_json` 추가 |
| `app/ingest/cli.py` | `extract-graph` 명령 |
| `app/eval/cli.py` | `kg-score` 명령 |
| `app/services/company_chat.py`, `app/agent/tools.py`, `app/agent/prompts.py` | 스키마와 도구 설명 연결 |
| `eval/kg_dataset.yaml`, `eval/kg_gold.yaml` | 관계 질문 8개, 추출 정답 |

---

### Task 1: 관계 질문 8개와 추출 전 기준 실행

**Files:**
- Create: `eval/kg_dataset.yaml`

**Interfaces:**
- Produces: `eval/kg_dataset.yaml`(Task 10에서 `eval/dataset.yaml`에 합친다), 추출 전 결과 파일 `eval/runs/<ts>_deepseek_agent_ext.json`

- [ ] **Step 1: 원문 표에서 정답을 확인한다.** Neo4j 청크(`metadata.section_title`이 `3. 타법인출자 현황(상세)` 또는 `2. 계열회사 현황(상세)`이고 `metadata.report_nm`이 `사업보고서`로 시작하는 최신 `metadata.rcept_dt`)를 읽고, 아래 질문의 정답(지분율은 기말 값, 기준일 포함)을 적는다.

- [ ] **Step 2: `eval/kg_dataset.yaml`을 쓴다.** 형식은 `eval/dataset.yaml`과 같다(`app/eval/dataset.py`의 `Item`). id는 `g0001`~`g0008`, `origin: manual`, `answerable: true`, `expected_tools: [query_ownership_graph]`이다. `must_include`에는 회사명과 지분율 숫자를 넣는다.
  - 삼성물산(00149655): 삼성물산이 지분을 가진 워치리스트 기업과 각 지분율은?
  - SK하이닉스(00164779): SK하이닉스의 지분을 가진 회사는?
  - 현대자동차(00164742): 현대자동차 그룹에 순환출자 고리가 있어?
  - 삼성생명(00126256): 삼성생명이 직접 또는 다른 회사를 거쳐 지분을 가진 상장 계열사는?
  - LG전자(00401731): LG전자와 LG에너지솔루션은 같은 기업집단이야?
  - F&F(01568413): F&F 계열회사는 몇 개야?
  - 삼성전자(00126380): 삼성전자가 경영참여 목적으로 출자한 회사는 몇 개야?
  - 기아(00106641): 기아의 지분을 가진 워치리스트 기업은?

- [ ] **Step 3: 형식을 확인한다.**
  Run: `uv run python -c "from app.eval.dataset import load_items; print(len(load_items('eval/kg_dataset.yaml')))"`
  Expected: `8`

- [ ] **Step 4: 추출 전 기준 실행을 한다.**
  Run: `uv run python -m app.eval run --provider deepseek --agent --external-mcp --judge claude --dataset eval/kg_dataset.yaml`
  Expected: 결과 파일 경로가 출력된다. 정답 수를 기록해 둔다(대부분 오답이나 모른다는 답일 것이다).

- [ ] **Step 4b: 기존 64문항 기준 실행을 한다.** 마지막 64문항 실행(2026-11-27) 뒤에 가드레일이 들어갔으므로, 회귀 비교의 기준을 지금 상태로 다시 잡는다.
  Run: `uv run python -m app.eval run --provider deepseek --agent --external-mcp --judge claude`
  Expected: 결과 파일 경로가 출력된다. Claude 사용 한도로 채점이 빠진 문항이 있으면 개수를 기록한다.

- [ ] **Step 5: 기록하고 커밋한다.** `docs/rag-quality-history.md`에 "추출 전 관계 질문 8개: 정답 n/8, 64문항 기준: 정답 m/64" 한 줄을 추가한다.

```bash
git add eval/kg_dataset.yaml docs/rag-quality-history.md
git commit -m "eval: 기업 관계 질문 8개와 추출 전 기준 실행"
```

---

### Task 2: 이름 정규화와 워치리스트 별칭

**Files:**
- Create: `app/kg/__init__.py`, `app/kg/names.py`
- Test: `tests/test_kg_names.py`

**Interfaces:**
- Produces: `name_key(name: str) -> str`, `watchlist_corp_code(name: str) -> str | None`

- [ ] **Step 1: 실패하는 테스트를 쓴다.**

```python
from app.kg.names import name_key, watchlist_corp_code

def test_name_key_merges_corporate_suffix_forms():
    keys = {name_key(n) for n in ["(주)삼성전자", "삼성전자㈜", "삼성전자 주식회사", "주식회사 삼성전자", " 삼성전자 "]}
    assert keys == {"삼성전자"}

def test_name_key_lowercases_and_drops_punctuation_spaces():
    assert name_key("F&F VIETNAM CO.,LTD") == name_key("f&f vietnam co ltd")

def test_watchlist_alias_resolves_korean_spelling():
    assert watchlist_corp_code("에스케이하이닉스 주식회사") == "00164779"
    assert watchlist_corp_code("엘지에너지솔루션") == "01515323"
    assert watchlist_corp_code("(주)에프앤에프") == "01568413"

def test_watchlist_match_is_exact_not_substring():
    assert watchlist_corp_code("삼성전자서비스㈜") is None
    assert watchlist_corp_code("(주)에프앤에프홀딩스") is None
```

- [ ] **Step 2: 실패를 확인한다.**
  Run: `uv run pytest tests/test_kg_names.py -q`
  Expected: FAIL (`ModuleNotFoundError: app.kg`)

- [ ] **Step 3: `app/kg/names.py`를 구현한다.**
  - `name_key`: `(주)`, `㈜`, `(유)`, `주식회사`를 떼고 공백과 `.`, `,`를 지운 뒤 소문자로 바꾼다.
  - `WATCHLIST_ALIASES: dict[str, list[str]]`(corp_code → 다른 표기)를 둔다. `watchlist_corp_code`는 워치리스트 이름과 별칭의 `name_key`가 **정확히 같을 때만** corp_code를 돌려준다.
  - 별칭 초기값: SK하이닉스 `에스케이하이닉스`, LG에너지솔루션 `엘지에너지솔루션`, LG전자 `엘지전자`, SK스퀘어 `에스케이스퀘어`, NAVER `네이버`, HD현대중공업 `에이치디현대중공업`, 신한지주 `신한금융지주`, KB금융 `케이비금융지주`·`KB금융지주`, F&F `에프앤에프`, 엘에스일렉트릭 `LS ELECTRIC`.

- [ ] **Step 4: 통과를 확인한다.**
  Run: `uv run pytest tests/test_kg_names.py -q`
  Expected: 4 passed

- [ ] **Step 5: 커밋한다.**

```bash
git add app/kg/__init__.py app/kg/names.py tests/test_kg_names.py
git commit -m "feat(kg): 기업 이름 정규화와 워치리스트 별칭"
```

---

### Task 3: 관계 섹션 고르기와 표 나누기

**Files:**
- Create: `app/kg/sections.py`
- Test: `tests/test_kg_sections.py`

**Interfaces:**
- Consumes: `app.vector.document.Document` (`metadata["section_title"]`)
- Produces:
  - `@dataclass(frozen=True) class RelationSections: rcept_no: str; group_summary: str | None; affiliates: str | None; investments: str | None`
  - `find_relation_sections(rcept_no: str, documents: list[Document]) -> RelationSections`
  - `header_line_count(text: str) -> int`
  - `split_table(text: str, max_tokens: int = 4000) -> list[str]`

- [ ] **Step 1: 실패하는 테스트를 쓴다.** 픽스처는 스펙에 나온 F&F의 타법인출자 섹션 모양으로 만든다(머리글 3줄과 데이터 행, 숫자만 있는 이어진 줄 하나).

```python
INVEST = (
    "3. 타법인출자 현황(상세)\n\n☞ 본문 위치로 이동\n"
    "(기준일 : | 2025년 12월 31일 | ) | (단위 : 백만원, 주, %)\n"
    "법인명 | 상장여부 | 최초취득일자 | 출자목적 | 최초취득금액 | 기초잔액 | 증가(감소) | 기말잔액 | 최근사업연도재무현황\n"
    "수량 | 지분율 | 장부가액 | 취득(처분) | 평가손익 | 수량 | 지분율 | 장부가액 | 총자산 | 당기순손익\n"
    "수량 | 금액\n"
    "에프앤에프차이나 | 비상장 | 2005.08.03 | 경영참여 | 1,121 | - | 100 | 4,682 | - | - | - | - | 100.00 | 4,682 | 488,109 | 26,348\n"
    "FNF HONGKONG LTD | 비상장 | 2017.09.22 | 경영참여 | 2,888 | 20,000,000 | 100 | 2,888 | - | - | - | 20,000,000 | 100.00 | 2,888 | 71,828 | 1,042\n"
)

def test_header_ends_before_first_data_row():
    assert header_line_count(INVEST) == 7   # 마지막 머리글 줄은 "수량 | 금액"

def test_split_repeats_header_and_keeps_every_row():
    big = INVEST + "".join(f"회사{i} | 비상장 | 2020.01.01 | 일반투자 | 1 | - | 1 | 1 | - | - | - | - | 1.00 | 1 | 1 | 1\n" for i in range(400))
    parts = split_table(big, max_tokens=1500)
    assert len(parts) > 1
    head = "\n".join(INVEST.splitlines()[:7])
    assert all(p.startswith(head) for p in parts)
    rows = [l for p in parts for l in p.splitlines()[7:]]
    assert sum(l.startswith("회사") for l in rows) == 400

def test_short_section_is_not_split():
    assert split_table(INVEST) == [INVEST]

def test_find_relation_sections_picks_three_titles():
    docs = [Document(text=t, metadata={"section_title": t.split("\n")[0]}) for t in
            ["IX. 계열회사 등에 관한 사항\n요약", "2. 계열회사 현황(상세)\n표", INVEST, "1. 회사의 개요\n본문"]]
    s = find_relation_sections("20260310000001", docs)
    assert s.group_summary.startswith("IX.") and s.affiliates.startswith("2.") and s.investments.startswith("3.")

def test_missing_section_is_none():
    s = find_relation_sections("r", [Document(text="2. 계열회사 현황(상세)\n표", metadata={"section_title": "2. 계열회사 현황(상세)"})])
    assert s.investments is None
```

- [ ] **Step 2: 실패를 확인한다.**
  Run: `uv run pytest tests/test_kg_sections.py -q`
  Expected: FAIL (ImportError)

- [ ] **Step 3: `app/kg/sections.py`를 구현한다.**
  - 제목 일치는 부분 문자열로 한다. 같은 제목이 여러 번 나오면 첫 번째를 쓴다.
  - `header_line_count`: `법인명` 또는 `기업명`이 들어간 첫 줄을 찾고, 그 뒤에서 숫자가 들어간 첫 줄의 인덱스를 돌려준다. 키워드가 없으면 0이다.
  - `split_table`: `app/vector/splitter.py`의 `_encoding()`(cl100k)으로 토큰을 센다. `max_tokens` 이하면 `[text]`를 돌려준다. 넘으면 머리글 뒤의 줄을 줄 경계에서 묶는다. 이때 **숫자만 있는 이어진 줄(한글·영문자가 없는 줄)은 앞 줄과 떼지 않는다.** 각 묶음 앞에는 머리글 줄을 붙인다.

- [ ] **Step 4: 통과를 확인한다.**
  Run: `uv run pytest tests/test_kg_sections.py -q`
  Expected: 5 passed

- [ ] **Step 5: 커밋한다.**

```bash
git add app/kg/sections.py tests/test_kg_sections.py
git commit -m "feat(kg): 관계 섹션 고르기와 머리글을 반복하는 표 나누기"
```

---

### Task 4: LLM 추출

**Files:**
- Create: `app/kg/extract.py`
- Modify: `app/llm/openai_compat.py` (`complete`에 `response_format`, `temperature` 인자를 더하고 `complete_json`을 추가)
- Test: `tests/test_kg_extract.py`, `tests/test_openai_compat.py`

**Interfaces:**
- Consumes: `RelationSections`, `split_table` (Task 3)
- Produces:
  - `OpenAICompatClient.complete_json(system_prompt: str, user_prompt: str) -> str`: `response_format={"type": "json_object"}`, `temperature=0`을 쓴다. `finish_reason == "length"`이면 `RuntimeError("응답이 출력 상한에서 잘렸습니다")`를 낸다.
  - `class JsonLlm(Protocol): def complete_json(self, system_prompt: str, user_prompt: str) -> str`
  - pydantic 모델:
    - `AffiliateRow(name: str, listed: bool | None = None, reg_no: str | None = None)`
    - `InvestmentRow(name: str, listed: bool | None = None, purpose: str | None = None, shares: float | None = None, ratio: float | None = None, book_value: float | None = None)`
    - `GroupExtraction(group_name: str | None, as_of: str | None, affiliates: list[AffiliateRow])`
    - `InvestmentExtraction(as_of: str | None, rows: list[InvestmentRow])`
    - `as_of`는 `YYYY-MM-DD` 형식이다.
  - `class ExtractionError(RuntimeError)`
  - `extract_group(llm: JsonLlm, sections: RelationSections) -> GroupExtraction`: 요약과 계열회사 상세를 함께 준다. 계열회사 상세가 길면 나눠서 부르고 `affiliates`를 이어 붙인다. 두 섹션이 다 없으면 빈 결과를 돌려준다.
  - `extract_investments(llm: JsonLlm, sections: RelationSections) -> InvestmentExtraction`: `split_table` 조각마다 부르고 `rows`를 이어 붙인다. 섹션이 없으면 빈 결과다.

- [ ] **Step 1: 실패하는 테스트를 쓴다.** 가짜 LLM은 받은 user 프롬프트를 기록하고, 정해 둔 JSON 문자열을 차례로 돌려준다.

```python
def test_extract_investments_parses_rows_and_concatenates_batches(): ...
    # 조각 2개 → LLM 2회 호출, rows는 두 응답을 이어 붙인 것
    assert [r.name for r in result.rows] == ["에프앤에프차이나", "FNF HONGKONG LTD"]
    assert result.rows[0].ratio == 100.0 and result.as_of == "2025-12-31"

def test_prompt_contains_section_text_and_copy_names_rule():
    # user 프롬프트에 원문 행이 그대로 들어 있고, system 프롬프트에 "원문 표기 그대로" 규칙이 있다
    assert "에프앤에프차이나 | 비상장" in llm.prompts[0][1]
    assert "원문 표기 그대로" in llm.prompts[0][0]

def test_invalid_json_raises_extraction_error():
    with pytest.raises(ExtractionError): extract_investments(FakeLlm(["not json"]), sections)

def test_truncated_response_raises():   # tests/test_openai_compat.py
    # finish_reason="length"인 가짜 응답 → complete_json이 RuntimeError
```

- [ ] **Step 2: 실패를 확인한다.**
  Run: `uv run pytest tests/test_kg_extract.py tests/test_openai_compat.py -q`
  Expected: FAIL

- [ ] **Step 3: 구현한다.**
  - system 프롬프트는 한국어로 쓰고 다음을 넣는다.
    - 출력 JSON 형식
    - "회사 이름은 원문 표기 그대로(㈜, (주) 포함) 적는다"
    - "지분율·수량·장부가액은 **기말잔액** 열의 값이다"
    - "숫자만 있는 줄은 앞 행의 이어진 셀이다"
    - "표에 없는 회사는 만들지 않는다"
    - "값이 `-`이면 null"
  - `pydantic.ValidationError`와 `json.JSONDecodeError`는 `ExtractionError`로 감싼다.

- [ ] **Step 4: 통과를 확인한다.**
  Run: `uv run pytest tests/test_kg_extract.py tests/test_openai_compat.py -q`
  Expected: 모두 pass

- [ ] **Step 5: 커밋한다.**

```bash
git add app/kg/extract.py app/llm/openai_compat.py tests/test_kg_extract.py tests/test_openai_compat.py
git commit -m "feat(kg): DeepSeek JSON 추출과 출력 잘림 감지"
```

---

### Task 5: 원문 대조 검증

**Files:**
- Create: `app/kg/validate.py`
- Test: `tests/test_kg_validate.py`

**Interfaces:**
- Consumes: `AffiliateRow`, `InvestmentRow` (Task 4), `name_key` (Task 2)
- Produces:
  - `@dataclass(frozen=True) class Dropped: kind: Literal["affiliate", "investment"]; name: str; reason: str`
  - 이유 문구는 정확히 `"원문에 없는 이름"`, `"원문에 없는 숫자"`, `"지분율 범위 밖"`, `"중복 행"` 네 가지다.
  - `validate_affiliates(rows: list[AffiliateRow], source: str) -> tuple[list[AffiliateRow], list[Dropped]]`
  - `validate_investments(rows: list[InvestmentRow], source: str) -> tuple[list[InvestmentRow], list[Dropped]]`

- [ ] **Step 1: 실패하는 테스트를 쓴다.** `INVEST`는 Task 3의 픽스처를 쓴다.

```python
def test_row_matching_source_is_kept():
    kept, dropped = validate_investments([InvestmentRow(name="에프앤에프차이나", ratio=100, book_value=4682)], INVEST)
    assert len(kept) == 1 and dropped == []

def test_invented_name_is_dropped():
    _, dropped = validate_investments([InvestmentRow(name="없는회사", ratio=10)], INVEST)
    assert dropped == [Dropped("investment", "없는회사", "원문에 없는 이름")]

def test_partial_cell_name_is_dropped():
    _, dropped = validate_investments([InvestmentRow(name="에프앤에프", ratio=100)], INVEST)
    assert dropped[0].reason == "원문에 없는 이름"

def test_number_not_in_that_row_is_dropped():
    # 2,888은 원문에 있지만 FNF HONGKONG 행의 값이다
    _, dropped = validate_investments([InvestmentRow(name="에프앤에프차이나", book_value=2888)], INVEST)
    assert dropped[0].reason == "원문에 없는 숫자"

def test_number_on_continuation_line_counts():
    src = INVEST + "삼성전자 | 상장 | - | 경영참여 | 1 | 2 | 3 | 4\n| 8.51 | 503,905\n"
    kept, _ = validate_investments([InvestmentRow(name="삼성전자", ratio=8.51, book_value=503905)], src)
    assert len(kept) == 1

def test_ratio_out_of_range_is_dropped():
    src = INVEST + "이상한회사 | 비상장 | 150\n"
    _, dropped = validate_investments([InvestmentRow(name="이상한회사", ratio=150)], src)
    assert dropped[0].reason == "지분율 범위 밖"

def test_identical_duplicates_merge_conflicting_duplicates_drop_both():
    a = InvestmentRow(name="에프앤에프차이나", ratio=100)
    assert len(validate_investments([a, a], INVEST)[0]) == 1
    kept, dropped = validate_investments([a, InvestmentRow(name="에프앤에프차이나", ratio=4682)], INVEST)
    assert kept == [] and {d.reason for d in dropped} == {"중복 행"}

def test_affiliate_name_must_be_a_cell():
    src = "상장 | 2 | (주)에프앤에프홀딩스 | 110111-0126783\n"
    kept, _ = validate_affiliates([AffiliateRow(name="(주)에프앤에프홀딩스"), AffiliateRow(name="에프앤에프")], src)
    assert [r.name for r in kept] == ["(주)에프앤에프홀딩스"]
```

- [ ] **Step 2: 실패를 확인한다.**
  Run: `uv run pytest tests/test_kg_validate.py -q`
  Expected: FAIL

- [ ] **Step 3: 구현한다.**
  - **이름:** 원문 줄을 `|`로 나눈 셀 중 `name_key(cell) == name_key(row.name)`인 셀이 있어야 한다.
  - **행 범위:** 이름이 일치한 줄과, 그 뒤에 이어지는 숫자만 있는 줄(한글·영문자 없음)까지다.
  - **숫자:** 행 범위의 숫자(쉼표 제거)를 float로 모아 둔다. `shares`·`ratio`·`book_value` 중 null이 아닌 값이 모두 그 안에 있어야 한다.
  - **검사 순서:** 이름 → 범위 → 숫자 → 중복.
  - **중복:** `name_key`로 묶는다. 모든 필드가 같으면 하나만 남기고, 다르면 그 이름의 행을 모두 `"중복 행"`으로 버린다.

- [ ] **Step 4: 통과를 확인한다.**
  Run: `uv run pytest tests/test_kg_validate.py -q`
  Expected: 8 passed

- [ ] **Step 5: 커밋한다.**

```bash
git add app/kg/validate.py tests/test_kg_validate.py
git commit -m "feat(kg): 추출 결과를 원문 셀과 행 숫자로 대조"
```

---

### Task 6: Neo4j 저장과 정리

**Files:**
- Create: `app/kg/store.py`
- Test: `tests/test_kg_store_live.py` (`RUN_NEO4J_LIVE=1`일 때만 돈다)

**Interfaces:**
- Consumes: `GroupExtraction`, `InvestmentExtraction` (Task 4), `name_key`, `watchlist_corp_code` (Task 2), `WatchedCompany`
- Produces:
  - `@dataclass(frozen=True) class WriteStats: owns: int; members: int; removed_nodes: int`
  - `class CompanyKgStore(driver)`:
    - `ensure_schema() -> None`: `Company.name_key`, `BusinessGroup.name_key`에 인덱스를 만든다(`IF NOT EXISTS`).
    - `latest_business_report(corp_code: str) -> str | None`: `Report`와 `FILED_BY`로 연결된 것 중 `report_nm`이 `사업보고서`로 시작하거나 `]사업보고서`를 포함하는 것을 고른다. `rcept_dt`, `rcept_no` 내림차순으로 첫 번째다.
    - `replace_company_relations(company: WatchedCompany, rcept_no: str, group: GroupExtraction, investments: InvestmentExtraction) -> WriteStats`
    - `watchlist_owns() -> list[tuple[str, str, float | None]]`: 양 끝이 모두 워치리스트인 (출자 corp_code, 피출자 corp_code, ratio)
    - `watchlist_groups() -> dict[str, str]`: 워치리스트 corp_code → 기업집단 `name_key`
- 저장 규칙 (한 트랜잭션):
  1. **회사 노드:** 워치리스트 이름이면 `MERGE (c:Company {corp_code})`하고 `SET c.name_key`. 아니면 `MERGE (c:Company {name_key})`하고 `ON CREATE SET name, reg_no`.
  2. **OWNS:** `company`에서 나가는 `OWNS`를 모두 지운 뒤 `ratio, shares, book_value, purpose, as_of, rcept_no`로 새로 만든다.
  3. **MEMBER_OF:** 모든 관계의 `rcept_nos`에서 `rcept_no`를 빼고, 비면 지운다. 그다음 `MERGE (g:BusinessGroup {name_key})`, `MERGE (c)-[m:MEMBER_OF]->(g)` 순서로 다시 만들고, `rcept_nos`에 추가(중복 없이)하고 `as_of = max`로 둔다. `listed`도 남긴다.
  4. **정리:** 관계가 없는 `Company`(단 `corp_code IS NULL`)와 `BusinessGroup`을 지우고 그 수를 `removed_nodes`로 돌려준다.

- [ ] **Step 1: 실DB 테스트를 쓴다.** 워치리스트가 아닌 가짜 기업 `WatchedCompany("테스트지주", "TEST0001", "")`로 실제 Neo4j에 쓰고, 끝나면 `TEST`로 시작하는 노드와 테스트용 이름 노드를 지운다.

```python
def test_replace_writes_owns_and_members(store): ...
    assert stats.owns == 2 and stats.members == 3

def test_rerun_is_idempotent(store):
    # 같은 입력으로 두 번 → OWNS/MEMBER_OF 개수가 같다

def test_rerun_removes_only_this_reports_support(store):
    # 보고서 R1(테스트지주)과 R2(테스트계열, corp_code TEST0002)가 모두 "테스트자회사"를 같은 그룹에 나열
    # R1을 다시 쓰면서 테스트자회사를 뺀다 → MEMBER_OF는 남고 rcept_nos == ["R2"]

def test_orphan_non_watchlist_company_is_removed(store):
    # 두 번째 실행에서 OWNS 대상이 바뀌면 이전 대상 노드가 사라진다
```

- [ ] **Step 2: 실패를 확인한다.**
  Run: `RUN_NEO4J_LIVE=1 uv run pytest tests/test_kg_store_live.py -q`
  Expected: FAIL (ImportError)

- [ ] **Step 3: `app/kg/store.py`를 구현한다.**

- [ ] **Step 4: 통과를 확인하고, 기본 테스트 모음에서는 건너뛰는지도 확인한다.**
  Run: `RUN_NEO4J_LIVE=1 uv run pytest tests/test_kg_store_live.py -q && uv run pytest -q`
  Expected: 4 passed, 이어서 전체 통과(새 실DB 테스트는 skipped)

- [ ] **Step 5: 커밋한다.**

```bash
git add app/kg/store.py tests/test_kg_store_live.py
git commit -m "feat(kg): 관계 그래프 저장, 재실행 정리, 채점용 조회"
```

---

### Task 7: 기업 1곳 실행과 `extract-graph` 명령

**Files:**
- Create: `app/kg/pipeline.py`
- Modify: `app/ingest/cli.py` (하위 명령 `extract-graph` 추가)
- Test: `tests/test_kg_pipeline.py`, `tests/test_ingest_cli.py`

**Interfaces:**
- Consumes: Task 3~6 전부, `DartApiClient.fetch_document`, `DartXmlDocumentReader`, `REQUEST_INTERVAL_SECONDS`
- Produces:
  - `@dataclass class CompanyRun: corp_code: str; name: str; status: Literal["ok", "no_report", "failed"]; rcept_no: str | None = None; affiliates: int = 0; investments: int = 0; dropped: list[Dropped] = field(default_factory=list); stats: WriteStats | None = None; error: str | None = None; rows: dict = field(default_factory=dict)`
    - `rows`에는 검증을 통과한 행을 담는다. 실행 결과 파일과 무작위 점검에 쓴다.
  - `run_company(company: WatchedCompany, *, dart, llm: JsonLlm, store: CompanyKgStore, dry_run: bool) -> CompanyRun`
  - 명령: `python -m app.ingest extract-graph [--corp CORP_CODE] [--dry-run] [--out PATH]`
    - `--out`의 기본값은 `logs/kg/<YYYYMMDD-HHMMSS>.json`이고, 모든 `CompanyRun`을 JSON으로 쓴다.
    - 기업마다 한 줄 요약을 출력한다(상태, 계열, 출자, 버린 행 수).
    - 실패한 기업이 하나라도 있으면 종료 코드는 1이다.

- [ ] **Step 1: 실패하는 테스트를 쓴다.** 가짜 dart, 가짜 LLM, 쓰기를 기록하는 가짜 store를 쓴다.

```python
def test_ok_run_writes_validated_rows(): ...
    assert run.status == "ok" and store.writes[0][1] == "R1"
    assert run.dropped == [Dropped("investment", "없는회사", "원문에 없는 이름")]

def test_failed_extraction_writes_nothing():
    # LLM이 깨진 JSON → status "failed", error 메시지 있음, store.writes == []

def test_missing_investment_section_still_writes_group():
    # 타법인출자 섹션 없음 → status "ok", investments == 0, 쓰기 1회

def test_no_report_skips_download():
    # store.latest_business_report → None → status "no_report", dart.fetched == []

def test_dry_run_does_not_write():
    assert store.writes == [] and run.status == "ok"
```

`tests/test_ingest_cli.py`에는 `extract-graph --corp 01568413 --dry-run`이 파싱되는지 확인하는 테스트를 하나 추가한다.

- [ ] **Step 2: 실패를 확인한다.**
  Run: `uv run pytest tests/test_kg_pipeline.py tests/test_ingest_cli.py -q`
  Expected: FAIL

- [ ] **Step 3: 구현한다.**
  - 순서: 최신 보고서 찾기 → `fetch_document` → `.xml` 파일마다 `DartXmlDocumentReader(...).read()`를 이어 붙이기 → `find_relation_sections` → 추출 → 검증 → (dry-run이 아니면) `replace_company_relations`
  - 예외는 기업 단위로 잡아 `failed`로 기록한다. 쓰기는 맨 마지막 한 번뿐이므로, 실패하면 아무것도 쓰지 않는다.
  - DART 호출 뒤에는 `REQUEST_INTERVAL_SECONDS`만큼 쉰다.
  - CLI는 `Settings`로 드라이버, `DartApiClient`, `OpenAICompatClient`를 만들고 `ensure_schema()`를 부른다. 로깅은 기존 `_setup_logging`을 쓴다.

- [ ] **Step 4: 통과를 확인하고, 실제 데이터로 dry-run을 한다.**
  Run: `uv run pytest -q && uv run python -m app.ingest extract-graph --corp 01568413 --dry-run`
  Expected: 테스트 전체 통과. F&F가 `ok`이고 계열 약 21개, 출자 약 16개(스펙의 요약표 기준)가 나온다. 버린 행이 있으면 이유를 확인한다.

- [ ] **Step 5: 커밋한다.**

```bash
git add app/kg/pipeline.py app/ingest/cli.py tests/test_kg_pipeline.py tests/test_ingest_cli.py
git commit -m "feat(kg): extract-graph 명령으로 기업별 관계 추출"
```

---

### Task 8: 추출 정답, 채점, 전체 추출과 합격선 확인

**Files:**
- Create: `app/kg/score.py`, `eval/kg_gold.yaml`
- Modify: `app/eval/cli.py` (하위 명령 `kg-score` 추가)
- Test: `tests/test_kg_score.py`

**Interfaces:**
- Consumes: `CompanyKgStore.watchlist_owns()`, `watchlist_groups()` (Task 6)
- Produces:
  - `eval/kg_gold.yaml` 형식:
    ```yaml
    owns:
      - {owner: "00149655", investee: "00126380", ratio: 5.05}   # 주석에 회사명, 기준일, 출처 rcept_no
    groups:
      - ["00126380", "00149655", "00126256", "00877059", "00126371"]
    ```
  - `@dataclass(frozen=True) class KgScore: owns_precision: float; owns_recall: float; ratio_match: float; group_precision: float; group_recall: float; missing: list[str]; extra: list[str]; wrong_ratio: list[str]`
  - `load_gold(path) -> tuple[set[tuple[str, str]], dict[tuple[str, str], float], set[frozenset[str]]]`
  - `score(gold_path, owns: list[tuple[str, str, float | None]], groups: dict[str, str]) -> KgScore`
    - 그룹 점수는 "같은 기업집단인 워치리스트 쌍"의 집합으로 계산한다.
    - `ratio_match`는 정답 쌍 중 지분율이 0.01 이내로 맞은 비율이다.
  - `passes(s: KgScore) -> bool`: `owns_precision >= 0.95 and group_precision >= 0.95 and ratio_match >= 0.95`
  - 명령: `python -m app.eval kg-score [--gold eval/kg_gold.yaml]`. 점수와 missing/extra/wrong_ratio 목록을 출력한다. 합격하면 종료 코드 0, 아니면 1이다.

- [ ] **Step 1: 실패하는 테스트를 쓴다.**

```python
def test_perfect_extraction_scores_one(tmp_path): ...
    assert s.owns_precision == s.owns_recall == s.ratio_match == 1.0 and passes(s)

def test_extra_edge_lowers_precision_and_is_listed(tmp_path): ...
    assert s.owns_precision == 0.5 and s.extra == ["00126380->00164779"]

def test_wrong_ratio_is_reported(tmp_path): ...
    assert s.ratio_match == 0.0 and not passes(s)

def test_group_pairs_from_membership(tmp_path):
    # 정답 그룹 {A,B,C}, 추출 A,B → g1, C → g2 → group_recall == 1/3, group_precision == 1.0
```

- [ ] **Step 2: 실패를 확인한다.**
  Run: `uv run pytest tests/test_kg_score.py -q`
  Expected: FAIL

- [ ] **Step 3: `app/kg/score.py`와 `kg-score` 명령을 구현한다.**

- [ ] **Step 4: 통과를 확인한다.**
  Run: `uv run pytest tests/test_kg_score.py -q`
  Expected: 4 passed

- [ ] **Step 5: `eval/kg_gold.yaml`을 만든다.**
  - 22개 기업의 최신 사업보고서 원문 청크(Task 1 Step 1과 같은 조회)에서, 타법인출자 표의 워치리스트 피출자 행을 모두 찾아 `owns`에 적는다(기말 지분율).
  - 계열회사 표로 그룹을 적는다(삼성 5, 현대차 3, SK 2, LG 2개사로 예상).
  - 정답은 **추출 결과를 보기 전에** 원문만 보고 적는다.

- [ ] **Step 6: 전체를 추출하고 채점한다.**
  Run: `uv run python -m app.ingest extract-graph && uv run python -m app.eval kg-score`
  Expected: 22개 기업이 모두 `ok`이고, `kg-score`의 종료 코드가 0이다.
  - **미달이면:** missing/extra/wrong_ratio와 버린 행을 보고 Task 4의 프롬프트를 고친 뒤 다시 실행한다. 최대 3회까지 한다.
  - **3회째도 미달이면:** 멈추고 점수와 원인을 보고한다(Task 9로 가지 않는다).

- [ ] **Step 7: 워치리스트 밖 행 20개를 점검한다.** 실행 결과 파일의 `rows`에서 워치리스트 밖 출자 행 20개를 무작위로 뽑아 원문과 대조하고, 틀린 수를 센다. 아울러 `reg_no`가 같은데 `name_key`가 다른 `Company` 쌍의 수를 Cypher로 세어 함께 기록한다(스펙의 "자동으로 합치지 않고 따로 센다").

- [ ] **Step 8: 기록하고 커밋한다.** `docs/rag-quality-history.md`에 점수, 시도 횟수, 버린 행 수, 무작위 점검 결과, DeepSeek 사용량을 한 줄로 남긴다.

```bash
git add app/kg/score.py app/eval/cli.py eval/kg_gold.yaml tests/test_kg_score.py app/kg/extract.py docs/rag-quality-history.md
git commit -m "feat(kg): 추출 정답과 채점, 22개 기업 추출 결과"
```

---

### Task 9: 그래프를 답변 경로에 연결

**Files:**
- Modify: `app/services/company_chat.py:57-95` (`CYPHER_ROUTER_PROMPT_TEMPLATE` 스키마와 설명, `SYSTEM_PROMPT_TEMPLATE`의 그래프 문구)
- Modify: `app/agent/tools.py:296-304` (`query_ownership_graph` 설명)
- Modify: `app/agent/prompts.py:8-18` (관계 질문 규칙)
- Test: `tests/test_agent_tools.py`, `tests/test_company_chat_split.py`

**Interfaces:**
- Consumes: Task 6의 스키마(노드·관계·속성 이름)
- Produces: `GRAPH_SCHEMA_TEXT`에 아래 줄이 포함된다.
  ```
  (:Company {corp_code, name, name_key, reg_no})
  (:BusinessGroup {name, name_key})
  (:Company)-[:OWNS {ratio, shares, book_value, purpose, as_of, rcept_no}]->(:Company)
  (:Company)-[:MEMBER_OF {listed, as_of, rcept_nos}]->(:BusinessGroup)
  ```

- [ ] **Step 1: 실패하는 테스트를 쓴다.**

```python
def test_graph_schema_includes_owns_and_member_of():
    assert "[:OWNS" in GRAPH_SCHEMA_TEXT and "[:MEMBER_OF" in GRAPH_SCHEMA_TEXT and "BusinessGroup" in GRAPH_SCHEMA_TEXT

def test_query_ownership_graph_description_has_path_examples():
    d = _tool(fake_ctx(), "query_ownership_graph").description
    assert "OWNS*1..3" in d and "출자" in d and "계열" in d

def test_agent_prompt_routes_relation_questions_to_graph():
    assert "지분·출자·계열" in AGENT_SYSTEM_PROMPT
```

- [ ] **Step 2: 실패를 확인한다.**
  Run: `uv run pytest tests/test_agent_tools.py tests/test_company_chat_split.py -q`
  Expected: 새 테스트 3개 FAIL

- [ ] **Step 3: 문구를 고친다.**
  - **라우터 템플릿:** "지분공시 제출인 관계"를 "지분공시 제출인, 출자, 계열 관계"로 넓히고, 스키마에 위 4줄을 추가한다. `스키마:\n`과 `\n\n현재 대상` 표시는 그대로 둔다(`GRAPH_SCHEMA_TEXT`가 이 표시로 자른다).
  - **기본 경로 시스템 프롬프트:** "그래프 정보 (지분공시 제출인 관계 …)"를 "그래프 정보 (지분·출자·계열 관계 및 뉴스 기사의 다른 기업 언급)"로 바꾼다.
  - **도구 설명:** 첫 문장을 "지분공시 제출인, 출자(OWNS), 계열(MEMBER_OF) 관계를 조회하는 …"으로 바꾸고 예시 3개를 넣는다.
    - 여러 단계 출자: `MATCH p=(:Company {corp_code:$c})-[:OWNS*1..3]->(x:Company) RETURN …`
    - 순환출자: `MATCH p=(a:Company {corp_code:$c})-[:OWNS*2..4]->(a) RETURN …`
    - 역방향: `MATCH (o:Company)-[r:OWNS]->(:Company {corp_code:$c}) RETURN o.name, r.ratio, r.as_of`
    - `$c` 자리는 현재 corp_code를 직접 쓰도록 안내한다. 경로 결과는 노드 전체가 아니라 `name`과 `ratio`만 돌려주라고 적는다.
  - **에이전트 프롬프트:** 규칙 1 뒤에 "지분·출자·계열 관계 질문은 query_ownership_graph를 쓰고, 지분율을 말할 때 기준일(as_of)과 출처 접수번호(rcept_no)를 함께 밝히세요."를 넣는다.

- [ ] **Step 4: 통과를 확인한다.**
  Run: `uv run pytest -q`
  Expected: 전체 통과

- [ ] **Step 5: 실제 질문 1개로 확인한다.** 서버를 재시작한 뒤 아래 요청을 보낸다.
  `curl -s -X POST localhost:8080/api/company-report/chat -H 'Content-Type: application/json' -d '{"question":"SK하이닉스의 지분을 가진 회사는?","corpCode":"00164779","agent":true,"provider":"deepseek"}'`
  Expected: 답에 SK스퀘어와 지분율, 기준일이 나온다. 요청 필드 이름은 `app/models.py`의 채팅 요청 모델을 따른다.

- [ ] **Step 6: 커밋한다.**

```bash
git add app/services/company_chat.py app/agent/tools.py app/agent/prompts.py tests/test_agent_tools.py tests/test_company_chat_split.py
git commit -m "feat(kg): 출자·계열 스키마를 Text2Cypher와 에이전트 도구에 연결"
```

---

### Task 10: 추출 후 평가, 회귀 확인, 문서

**Files:**
- Modify: `eval/dataset.yaml` (kg 문항 8개 합치기), `docs/rag-quality-history.md`, `docs/guide/rag.md` (그래프 스키마와 "그래프 생성 과정")

- [ ] **Step 1: 관계 질문 8개를 추출 후 상태로 실행하고 비교한다.**
  Run: `uv run python -m app.eval run --provider deepseek --agent --external-mcp --judge claude --dataset eval/kg_dataset.yaml`
  Run: `uv run python -m app.eval compare <Task 1 결과 파일> <이번 결과 파일>`
  Expected: 정답 수가 Task 1보다 늘어난다.

- [ ] **Step 2: 기존 64문항 회귀를 확인한다.**
  Run: `uv run python -m app.eval run --provider deepseek --agent --external-mcp --judge claude`
  Run: `uv run python -m app.eval compare <Task 1 Step 4b 결과 파일> <이번 결과 파일>`
  Expected: 기존 문항 정답 수의 감소가 2 이하다. 넘으면 문항별 변화를 보고하고 멈춘다.

- [ ] **Step 3: kg 문항을 정답셋에 합친다.** `eval/kg_dataset.yaml`의 8개 항목을 `eval/dataset.yaml` 끝에 붙이고 `kg_dataset.yaml`은 지운다.
  Run: `uv run python -c "from app.eval.dataset import load_items; print(len(load_items('eval/dataset.yaml')))"`
  Expected: `72`

- [ ] **Step 4: 문서를 갱신한다.**
  - `docs/guide/rag.md`: 스키마 mermaid에 `BusinessGroup`, `OWNS`, `MEMBER_OF`를 추가한다. "그래프 생성 과정"에 3번 항목(사업보고서 관계 섹션의 LLM 추출, 검증, `extract-graph` 실행법)을 넣는다. "본문에서 LLM으로 … 방식은 아닙니다" 문장은 범위에 맞게 고친다.
  - `docs/rag-quality-history.md`: 전후 비교와 회귀 결과를 한 줄로 기록한다.

- [ ] **Step 5: 커밋한다.**

```bash
git add eval/dataset.yaml eval/kg_dataset.yaml docs/guide/rag.md docs/rag-quality-history.md
git commit -m "docs: 기업 관계 그래프 추출 결과와 평가 기록"
```
