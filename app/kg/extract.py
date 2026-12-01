"""관계 섹션을 LLM(DeepSeek)에 주고 정해 둔 형태의 JSON으로 계열회사·출자 행을 받는다."""
from __future__ import annotations

import json
from typing import Protocol

from pydantic import BaseModel, ValidationError

from app.kg.sections import RelationSections, split_table

# 요약 섹션은 맨 앞의 기업집단 이름과 계열회사 수만 쓴다. 뒤쪽 계열사간 출자 행렬은 크고 필요 없다.
GROUP_SUMMARY_CHARS = 2000


class JsonLlm(Protocol):
    def complete_json(self, system_prompt: str, user_prompt: str) -> str: ...


class AffiliateRow(BaseModel):
    name: str
    listed: bool | None = None
    reg_no: str | None = None
    domestic: bool | None = None  # LLM이 아니라 원문 대조(validate)가 법인등록번호 칸으로 정한다


class InvestmentRow(BaseModel):
    name: str
    listed: bool | None = None
    purpose: str | None = None
    shares: float | None = None
    ratio: float | None = None
    book_value: float | None = None


class GroupExtraction(BaseModel):
    group_name: str | None = None
    as_of: str | None = None
    affiliates: list[AffiliateRow] = []


class InvestmentExtraction(BaseModel):
    as_of: str | None = None
    rows: list[InvestmentRow] = []


class ExtractionError(RuntimeError):
    pass


_COMMON_RULES = """규칙:
- 회사 이름은 원문 표기 그대로(㈜, (주), 띄어쓰기 포함) 적는다. 줄이거나 번역하지 않는다.
- 표에 없는 회사는 만들지 않는다. 표의 모든 회사 행을 빠짐없이 적는다.
- 숫자만 있는 줄은 바로 앞 행의 셀이 줄바꿈으로 쪼개진 것이다. 앞 행에 이어 읽는다.
- 값이 '-'이거나 비어 있으면 null이다. 숫자는 쉼표 없이 숫자로 적는다.
- as_of는 표의 기준일을 YYYY-MM-DD로 적는다. 없으면 null.
- JSON 객체 하나만 출력한다."""

GROUP_SYSTEM_PROMPT = f"""당신은 DART 사업보고서의 표를 구조화하는 도구입니다.
'계열회사 등에 관한 사항' 요약과 '계열회사 현황(상세)' 표를 읽고 다음 JSON을 출력하세요.
{{"group_name": 기업집단의 명칭, "as_of": 기준일, "affiliates": [{{"name": 기업명, "listed": 상장이면 true 비상장이면 false, "reg_no": 법인등록번호}}]}}
국내 계열회사 표와 해외 계열회사(해외법인) 표가 따로 있으면 둘 다 빠짐없이 적는다. 해외 법인은 reg_no가 없으면 null이다.
{_COMMON_RULES}"""

INVESTMENT_SYSTEM_PROMPT = f"""당신은 DART 사업보고서의 표를 구조화하는 도구입니다.
'타법인출자 현황(상세)' 표를 읽고 다음 JSON을 출력하세요.
{{"as_of": 기준일, "rows": [{{"name": 법인명, "listed": 상장이면 true 비상장이면 false, "purpose": 출자목적, "shares": 수량, "ratio": 지분율(%), "book_value": 장부가액}}]}}
shares, ratio, book_value는 모두 기말잔액 열의 값이다(기초잔액이 아니다).
'계', '합계' 행은 회사가 아니므로 적지 않는다.
{_COMMON_RULES}"""


def _ask(llm: JsonLlm, system: str, user: str, model: type[BaseModel]) -> BaseModel:
    try:
        return model.model_validate(json.loads(llm.complete_json(system, user)))
    except (json.JSONDecodeError, ValidationError) as e:
        raise ExtractionError(f"추출 결과 형식 오류: {e}") from e


def extract_group(llm: JsonLlm, sections: RelationSections, max_tokens: int = 4000) -> GroupExtraction:
    if sections.group_summary is None and sections.affiliates is None:
        return GroupExtraction()
    summary = (sections.group_summary or "")[:GROUP_SUMMARY_CHARS]
    parts = split_table(sections.affiliates, max_tokens) if sections.affiliates else [""]
    result = GroupExtraction()
    for part in parts:
        user = f"[계열회사 등에 관한 사항 요약]\n{summary}\n\n[계열회사 현황(상세)]\n{part}"
        got = _ask(llm, GROUP_SYSTEM_PROMPT, user, GroupExtraction)
        result.group_name = result.group_name or got.group_name
        result.as_of = result.as_of or got.as_of
        result.affiliates.extend(got.affiliates)
    return result


def extract_investments(llm: JsonLlm, sections: RelationSections, max_tokens: int = 4000) -> InvestmentExtraction:
    if sections.investments is None:
        return InvestmentExtraction()
    result = InvestmentExtraction()
    for part in split_table(sections.investments, max_tokens):
        got = _ask(llm, INVESTMENT_SYSTEM_PROMPT, f"[타법인출자 현황(상세)]\n{part}", InvestmentExtraction)
        result.as_of = result.as_of or got.as_of
        result.rows.extend(got.rows)
    return result
