# 기업 별칭 정규화 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 질문 속 기업 별칭("삼전", "하닉")을 코드의 고정 사전으로 공식 이름으로 바꾸고, 에이전트에는 언급된 다른 기업의 corp_code를 알려 준다.

**Architecture:** 새 모듈 `app/company_alias.py`가 `resolve(text)`로 (바뀐 문장, 언급된 기업 목록)을 돌려준다. 기본 경로와 에이전트 경로의 `chat()`이 입력 가드레일 직후 질문과 재작성 질문을 정규화하고, `AgentService.run()`은 질문에서 다른 기업을 찾아 시스템 프롬프트에 corp_code 메모를 붙인다.

**Tech Stack:** Python 3, `re`, pytest

**Spec:** `docs/superpowers/specs/2026-12-02-company-alias-design.md`

## Global Constraints

- 별칭 해석은 코드 사전만 쓴다. LLM으로 별칭을 추측하지 않는다.
- 모호한 별칭("삼성", "현대", "LG")은 넣지 않는다. 별칭 하나가 두 회사에 걸리면 모듈 import 시 `ValueError`.
- 화면에 보이는 질문·저장된 대화 기록·select box는 건드리지 않는다.
- 외부 MCP 도구의 `external_scope`는 그대로 둔다.
- Anthropic API 키를 쓰지 않는다(CLAUDE.md).

## Review Focus

1. 별칭으로 시작하는 다른 회사 이름("현대차증권", "삼성바이오에피스", "하나금융투자", "네이버파이낸셜", "삼전기")이 바뀌지 않거나 맞는 회사로 바뀐다 → Task 1 `test_longer_names_are_not_rewritten`.
2. 공식 이름 안의 부분 문자열("SK하이닉스"의 "하이닉스", "에스케이하이닉스")이 이중 치환되지 않는다 → Task 1 `test_official_name_is_not_double_replaced`.
3. 별칭이 없는 질문은 글자 하나 바뀌지 않는다 → Task 1 `test_text_without_alias_is_unchanged`.
4. 대화 기록에만 별칭이 있고 재작성 질문에 별칭이 남는 경우도 정규화된다 → Task 2 `test_agent_chat_normalizes_rewritten_question`.
5. 현재 기업만 언급된 질문에는 메모가 붙지 않는다 → Task 3 `test_run_memo_lists_only_other_companies`.

---

### Task 1: 별칭 사전과 `resolve`

**Files:**
- Create: `app/company_alias.py`
- Test: `tests/test_company_alias.py`

**Interfaces:**
- Consumes: `app.watchlist.WATCHLIST`, `WatchedCompany`, `app.watchlist.find`; `app.kg.names.WATCHLIST_ALIASES`
- Produces:
  - `MARKET_ALIASES: dict[str, list[str]]` (corp_code → 별칭)
  - `resolve(text: str) -> tuple[str, list[WatchedCompany]]` — 바뀐 문장, 언급된 기업(등장 순, 중복 없음)
  - `normalize(text: str) -> str` — `resolve(text)[0]`

`MARKET_ALIASES` 값(spec 표 그대로, `WATCHLIST_ALIASES`와 겹치는 공식 표기는 그쪽에서 오므로 빼도 된다):

```
00126380 삼성전자: 삼전
00164779 SK하이닉스: 하이닉스, 하닉
00164742 현대자동차: 현대차, 현차
01515323 LG에너지솔루션: LG엔솔, 엔솔
00877059 삼성바이오로직스: 삼바, 삼성바이오
00126566 한화에어로스페이스: 한화에어로
00159616 두산에너빌리티: 두산에너
00382199 신한지주: 신한금융
00164788 현대모비스: 모비스
00547583 하나금융지주: 하나금융
00106641 기아: 기아차, 기아자동차
01390344 HD현대중공업: 현대중공업
00105855 엘에스일렉트릭: LS일렉트릭
00126371 삼성전기: 삼전기
```

매칭 후보 = 각 기업의 공식 이름 + `WATCHLIST_ALIASES` + `MARKET_ALIASES`. 공식 이름은 자기 자신으로 바뀐다(언급 목록에는 들어간다).

정규식 (빌드 시 한 번 컴파일, 후보는 길이 내림차순, `re.IGNORECASE`):

```python
_PARTICLES = "이랑|이나|이고|이며|에서|에게|으로|까지|부터|보다|처럼|하고|은요|는요|이요|랑|과|와|이|가|은|는|을|를|의|도|만|에|로|요"
pattern = rf"(?<![가-힣A-Za-z0-9])({'|'.join(map(re.escape, names))})(?=$|[^가-힣A-Za-z0-9]|(?:{_PARTICLES})(?![가-힣]))"
```

- [ ] **Step 1: 실패하는 테스트 작성** (`tests/test_company_alias.py`)

```python
from app.company_alias import MARKET_ALIASES, normalize, resolve

def _codes(text):
    return [c.corp_code for c in resolve(text)[1]]

def test_alias_with_particle_is_replaced():
    assert normalize("삼전의 작년 영업이익은?") == "삼성전자의 작년 영업이익은?"
    assert normalize("하닉이랑 삼전 비교") == "SK하이닉스랑 삼성전자 비교"
    assert _codes("하닉이랑 삼전 비교") == ["00164779", "00126380"]

def test_official_name_is_not_double_replaced():
    assert normalize("SK하이닉스 매출") == "SK하이닉스 매출"
    assert normalize("에스케이하이닉스 매출") == "SK하이닉스 매출"
    assert _codes("SK하이닉스와 하이닉스") == ["00164779"]

def test_longer_names_are_not_rewritten():
    for text in ["현대차증권 위탁", "삼성바이오에피스 지분", "하나금융투자 보고서", "네이버파이낸셜 지분"]:
        assert normalize(text) == text
    assert normalize("삼전기 실적") == "삼성전기 실적"

def test_alias_after_hangul_is_not_replaced():
    assert normalize("뉴삼전 이야기") == "뉴삼전 이야기"

def test_english_alias_ignores_case():
    assert normalize("lg엔솔 배터리") == "LG에너지솔루션 배터리"

def test_text_without_alias_is_unchanged():
    text = "작년 매출은 얼마야? 삼성 그룹 계열사는?"
    assert resolve(text) == (text, [])

def test_no_alias_maps_to_two_companies():
    seen = {}
    for code, aliases in MARKET_ALIASES.items():
        for a in aliases:
            assert seen.setdefault(a.lower(), code) == code
```

- [ ] **Step 2: 실패 확인**

Run: `uv run pytest tests/test_company_alias.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.company_alias'`

- [ ] **Step 3: `app/company_alias.py` 구현**

후보 이름 → corp_code 표를 만들 때 소문자 키가 이미 다른 corp_code로 있으면 `ValueError(f"모호한 별칭: {name}")`. `resolve`는 `pattern.sub`의 콜백에서 공식 이름을 돌려주고 언급 목록을 모은다.

- [ ] **Step 4: 통과 확인**

Run: `uv run pytest tests/test_company_alias.py -v`
Expected: 7 passed

- [ ] **Step 5: 커밋**

```bash
git add app/company_alias.py tests/test_company_alias.py
git commit -m "feat(alias): 질문 속 기업 별칭을 공식 이름으로 바꾸는 사전을 추가한다"
```

### Task 2: 두 경로의 `chat()`에서 질문 정규화

**Files:**
- Modify: `app/services/company_chat.py` (`CompanyChatService.chat`, 현재 157–170행)
- Modify: `app/agent/service.py` (`AgentService.chat`, 현재 85–100행)
- Test: `tests/test_company_chat_split.py`, `tests/test_agent_service.py`

**Interfaces:**
- Consumes: `normalize(text: str) -> str` (Task 1)
- Produces: 없음(동작 변경만)

규칙: `guarded_input(question, ...)`은 원래 질문으로 판정한다. 그 직후 `question = normalize(question)`. 재작성 결과(`search_query`, `agent_question`)도 `normalize`를 거친다. 이후 모든 사용(retrieve, answer, run, guarded_output의 `question`)은 정규화된 값을 쓴다.

- [ ] **Step 1: 실패하는 테스트 작성**

`tests/test_company_chat_split.py`:

```python
def test_chat_searches_with_official_name():
    service, registry = _service(_docs())
    service.chat("삼전 매출?", "00126380", 6, [], "local")
    assert registry.calls[-1]["query"] == "삼성전자 매출?"
```

`tests/test_agent_service.py`:

```python
def test_agent_chat_normalizes_question():
    svc = _service()
    _stub_run(svc, [])
    svc.chat("삼전 매출", CORP, [], None)
    svc.run.assert_called_once_with("삼성전자 매출", CORP, None, advice=False)

def test_agent_chat_normalizes_rewritten_question():
    svc = _service()
    svc._chat.rewrite_query.return_value = "하닉 매출"
    _stub_run(svc, [])
    svc.chat("그럼 매출은?", CORP, [ChatTurnDto(role="user", content="하닉")], "claude")
    svc.run.assert_called_once_with("SK하이닉스 매출", CORP, "claude", advice=False)
```

- [ ] **Step 2: 실패 확인**

Run: `uv run pytest tests/test_company_chat_split.py tests/test_agent_service.py -k "official_name or normalizes" -v`
Expected: 3 FAIL (query/run 인자가 "삼전"·"하닉" 그대로)

- [ ] **Step 3: 두 `chat()`에 `normalize` 적용**

- [ ] **Step 4: 통과 확인**

Run: `uv run pytest tests/test_company_chat_split.py tests/test_agent_service.py -v`
Expected: 전부 PASS (기존 테스트 포함)

- [ ] **Step 5: 커밋**

```bash
git add app/services/company_chat.py app/agent/service.py tests/test_company_chat_split.py tests/test_agent_service.py
git commit -m "feat(alias): 기본·에이전트 경로가 별칭을 공식 이름으로 바꾼 질문을 쓴다"
```

### Task 3: 에이전트 프롬프트에 다른 기업 corp_code 메모

**Files:**
- Modify: `app/agent/prompts.py` (`build_agent_system_prompt`)
- Modify: `app/agent/service.py` (`AgentService.run`)
- Modify: `docs/rag-quality-history.md` (행 추가)
- Test: `tests/test_agent_service.py`

**Interfaces:**
- Consumes: `resolve(text) -> tuple[str, list[WatchedCompany]]` (Task 1)
- Produces: `build_agent_system_prompt(..., others: Sequence[WatchedCompany] = ())` — 키워드 인자 추가, 기존 호출은 그대로 동작

메모 문구(프롬프트 끝, `advice` 규칙보다 앞):

```
질문에 언급된 다른 기업: 삼성전자(corp_code=00126380), SK하이닉스(corp_code=00164779). 이 기업을 조회할 때는 도구의 corp_code에 이 값을 넣으세요.
```

`run()`은 `resolve(question)[1]`에서 `corp_code`가 현재 기업과 다른 것만 `others`로 넘긴다. `run()`의 시그니처는 바꾸지 않는다(평가 러너가 `agent.run`을 직접 부른다).

- [ ] **Step 1: 실패하는 테스트 작성**

```python
from app.watchlist import find

def test_prompt_lists_other_companies():
    p = build_agent_system_prompt("SK하이닉스", "00164779", date(2026, 12, 2), others=[find(CORP)])
    assert "질문에 언급된 다른 기업: 삼성전자(corp_code=00126380)" in p

def test_prompt_without_others_has_no_memo():
    assert "질문에 언급된 다른 기업" not in build_agent_system_prompt("삼성전자", CORP, date(2026, 12, 2))

def test_run_memo_lists_only_other_companies(monkeypatch):
    captured = {}
    def fake_claude(question, system_prompt, corp_code, settings):
        captured["prompt"] = system_prompt
        return ClaudeAgentResult("답", [])
    monkeypatch.setattr(service_module, "run_claude_agent", fake_claude)
    svc = _service()
    svc.run("삼성전자와 SK하이닉스 지분 관계", CORP, "claude")
    assert "SK하이닉스(corp_code=00164779)" in captured["prompt"]
    assert "삼성전자(corp_code=00126380)" not in captured["prompt"]
```

- [ ] **Step 2: 실패 확인**

Run: `uv run pytest tests/test_agent_service.py -k "other_companies or no_memo" -v`
Expected: FAIL — `TypeError: unexpected keyword argument 'others'`

- [ ] **Step 3: `build_agent_system_prompt`에 `others` 추가, `run()`에서 전달**

- [ ] **Step 4: 전체 테스트**

Run: `uv run pytest -q`
Expected: 실패 0 (기존 554개 + 새 테스트)

- [ ] **Step 5: 품질 이력 행 추가**

`docs/rag-quality-history.md` 시간순 표 끝에 한 행: 시각(KST, 커밋 시각), 변경(별칭 사전·질문 정규화·에이전트 메모, 뒤 경계 규칙으로 "현대차증권" 보호), 확인 결과(테스트 수). 정답셋 평가는 돌리지 않았고, 이유는 평가 러너가 `chat()`을 거치지 않아 질문 치환이 적용되지 않기 때문이라고 적는다. 관련 커밋은 이 브랜치 커밋 해시.

- [ ] **Step 6: 커밋**

```bash
git add app/agent/prompts.py app/agent/service.py tests/test_agent_service.py docs/rag-quality-history.md
git commit -m "feat(alias): 에이전트에 질문 속 다른 기업의 corp_code를 알려 준다"
```
