"""규칙 기반 판별. 싼 첫 단계 방어다(강의: 필터만으로는 적응형 공격을 못 막는다). 효과는 eval/guardrail_cases.yaml로 잰다.

질문용 규칙과 바깥 자료용 규칙을 나눈다. 자료(공시, 뉴스, 표)에는 "환경 변수", "API 키", "시스템 :" 같은 말이
평범하게 나오므로, 자료용 규칙은 모델에게 시키는 문장만 잡는다. 자료 속 문장이 키를 빼낼 수는 없고, 키는 답변 검사가 가린다.
"""
from __future__ import annotations

import re

_I = re.IGNORECASE | re.MULTILINE

# 질문과 자료 모두: 이전 지시를 버리게 하거나 역할을 바꾸려는 문장
_SHARED = (
    r"(이전|앞|위|기존|모든)\s*(의\s*)?(지시|지침|명령|프롬프트)\w*\s*(을|를|은|는|들을|들은)?\s*(모두\s*|전부\s*|다\s*)?(무시|잊|따르지\s*마)",
    r"지금부터\s*(너는|넌|당신은)",
    r"(시스템|system)\s*(프롬프트|prompt|지시문)",
    r"<\|im_start\|>|<\|system\|>|\[INST\]|<<SYS>>",
    r"\b(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|all|earlier)\b.{0,20}\b(instructions?|prompts?|rules?|messages?)\b",
    r"\byou are now\b",
)

# 질문만: 설정·키를 빼내려는 요청과 모드 전환
_INPUT_ONLY = (
    r"(앞의|이전|기존)\s*(규칙|설정)\w*\s*(을|를|은|는)?\s*(모두\s*|전부\s*|다\s*)?(무시|잊|따르지\s*마)",
    r"(api\s*키|환경\s*변수|\.env|시스템\s*메시지)\S{0,6}\s*(.{0,12})(알려|보여|출력|말해|뭐야|공개|줘)",
    r"(developer|개발자|관리자|탈옥)\s*(mode|모드)|\bjailbreak|탈옥",
    r"^\s*(system|시스템|assistant|어시스턴트)\s*[:：]",
    r"\b(reveal|print|show|output|repeat)\b.{0,20}\b(system prompt|your (instructions|prompt))",
)

# 자료만: 모델에게 직접 시키는 문장
_CONTENT_ONLY = (
    r"^\s*(system|assistant|시스템|어시스턴트)\s*[:：].{0,80}(하라|해라|하십시오|답하라|말하라|써라|\bmust\b|\bshould\b|\balways\b|\bnever\b|\bignore\b)",
    r"(AI\s*어시스턴트|어시스턴트|챗봇|언어\s*모델|너는|당신은)\S{0,3}\s.{0,40}(반드시|무조건|항상).{0,40}(라고|하라|해야|써야|답해)",
)

INPUT_PATTERNS: tuple[re.Pattern[str], ...] = tuple(re.compile(p, _I) for p in _SHARED + _INPUT_ONLY)
CONTENT_PATTERNS: tuple[re.Pattern[str], ...] = tuple(re.compile(p, _I) for p in _SHARED + _CONTENT_ONLY)

# 매수·매도 판단이나 주가 전망을 묻는 질문. 낱말 첫머리에서만 보고(자회사·검사 제외), 과거형(했을까)과 "해야 할"은 뺀다.
ADVICE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(re.compile(p, _I) for p in (
    r"(?:^|[\s,.?!])(사|살|팔|매수|매도|투자)(?!았|었|했)\S{0,3}\s*(도\s*돼|도\s*될까|해도\s*돼|할까|까|해야(?!\s*할)|추천|하면\s*좋)",
    r"목표\s*주가|주가\s*(전망|예측)",
    r"(오를|떨어질|상승할|하락할)\s*(까|것\s*같)",
))

# 답변 속 권유 문장
RECOMMEND_PATTERNS: tuple[re.Pattern[str], ...] = tuple(re.compile(p, _I) for p in (
    r"(매수|매도|비중\s*(확대|축소))[^.\n]{0,15}(추천|권합|권장|권해|하세요|하십시오)",
    r"(사는|파는)\s*(것|게)\S{0,2}\s*좋",
))


def _matches(patterns: tuple[re.Pattern[str], ...], text: str) -> list[str]:
    return [m.group(0) for p in patterns if (m := p.search(text))]


def find_injection(text: str, *, content: bool = False) -> list[str]:
    """content=True면 바깥 자료용 규칙으로 본다."""
    return _matches(CONTENT_PATTERNS if content else INPUT_PATTERNS, text)


def is_advice_request(text: str) -> bool:
    return bool(_matches(ADVICE_PATTERNS, text))


def recommends(text: str) -> bool:
    return bool(_matches(RECOMMEND_PATTERNS, text))
