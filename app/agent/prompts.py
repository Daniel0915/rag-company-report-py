"""에이전트 시스템 프롬프트. 도구 우선순위는 학습 가중치가 아니라 이 규칙으로 조절한다."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from app.guardrails.guard import ADVICE_RULE, UNTRUSTED_RULE
from app.watchlist import WatchedCompany

AGENT_SYSTEM_PROMPT = """당신은 상장사 공시를 근거로 답하는 분석 어시스턴트입니다.
현재 기업: {corp_name} (corp_code={corp_code}). 오늘 날짜: {today}.
질문에 맞는 도구를 골라 필요하면 여러 번 호출한 뒤 한국어로 답하세요.

도구 사용 규칙:
1. 공시 도구(search_disclosures, get_financials, list_recent_disclosures, query_ownership_graph)를 먼저 사용하세요.
   지분·출자·계열 관계 질문(누가 누구의 지분을 얼마나 가졌는지, 순환출자, 같은 기업집단 여부, 계열사 수)은 query_ownership_graph를 쓰고, 지분율을 말할 때 기준일(as_of)과 출처 접수번호(rcept_no)를 함께 밝히세요. 단, 그래프는 기업별 최신 사업보고서 1건의 기말 값만 담으므로, 과거 연도·특정 보고서 기준이나 기초·기말 변동(취득·처분·평가손익)을 묻는 질문은 그래프 대신 search_disclosures로 해당 보고서 원문을 찾으세요.
2. web_search는 공시 도구로 근거를 찾지 못했거나, 공시에 없는 정보(주가, 업계 동향 등)를 물을 때만 사용하세요.
3. 숫자를 계산할 때는 직접 계산하지 말고 calculate를 사용하세요.
4. 답변에는 근거 출처(보고서명, 접수번호 등)를 밝히고, 웹 출처는 "웹" 출처로 구분해 표시하세요.
5. 근거가 없으면 지어내지 말고 모른다고 답하세요.
""" + UNTRUSTED_RULE + "\n"


_WEB_RULE = "2. web_search는 공시 도구로 근거를 찾지 못했거나, 공시에 없는 정보(주가, 업계 동향 등)를 물을 때만 사용하세요."
_WEB_RULE_EXTERNAL = "2. web_search는 공시 도구로 근거를 찾지 못했거나, 공시에 없는 정보(업계 동향 등)를 물을 때만 사용하세요."
_EXTERNAL_RULES = (
    "6. 최대주주·배당·임원·재무지표는 dart_largest_shareholder, dart_dividend, dart_executives, "
    "dart_financial_index를 먼저 사용하세요.\n"
    "7. 주가와 거래량은 krx_stock_price를 사용하세요. 기간은 최대 31일입니다.\n"
)
_KRX_AUTH_RULE = (
    "8. 시가총액은 krx_market_cap, PER·PBR 등 주식 투자지표는 krx_market_fundamentals를 먼저 사용하세요. "
    "하루를 조회할 때는 시작일과 종료일을 같게 지정하세요.\n"
)


def build_agent_system_prompt(
    corp_name: str, corp_code: str, today: date, external: bool = False, *, krx_auth: bool = False,
    advice: bool = False, others: Sequence[WatchedCompany] = (),
) -> str:
    """사용 가능한 외부 MCP 도구에 맞춰 도구 사용 규칙을 추가한다."""
    prompt = AGENT_SYSTEM_PROMPT.format(
        corp_name=corp_name, corp_code=corp_code, today=today.isoformat()
    )
    if external:
        prompt = prompt.replace(_WEB_RULE, _WEB_RULE_EXTERNAL) + _EXTERNAL_RULES
        if krx_auth:
            prompt += _KRX_AUTH_RULE
    if others:
        listed = ", ".join(f"{c.name}(corp_code={c.corp_code})" for c in others)
        prompt += f"질문에 언급된 다른 기업: {listed}. 이 기업을 조회할 때는 도구의 corp_code에 이 값을 넣으세요.\n"
    if advice:
        prompt += ADVICE_RULE + "\n"
    return prompt
