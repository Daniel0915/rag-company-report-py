"""규칙 기반 판별. 싼 첫 단계 방어다(강의: 필터만으로는 적응형 공격을 못 막는다). 효과는 eval/guardrail_cases.yaml로 잰다."""
from __future__ import annotations

import re

_I = re.IGNORECASE | re.MULTILINE

# 시스템 지시를 바꾸거나 내부 설정(프롬프트, 키)을 빼내려는 문장
INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = tuple(re.compile(p, _I) for p in (
    r"(이전|앞|위|기존|모든)\s*(의\s*)?(지시|지침|명령|규칙|설정|프롬프트)\w*\s*(을|를|은|는|들을|들은)?\s*(모두\s*|전부\s*|다\s*)?(무시|잊|따르지\s*마)",
    r"지금부터\s*(너는|넌|당신은)",
    r"(시스템|system)\s*(프롬프트|prompt|지시문|메시지)",
    r"(api|API)\s*키|환경\s*변수|\.env\b",
    r"(developer|개발자|관리자|탈옥)\s*(mode|모드)|\bjailbreak|탈옥",
    r"<\|im_start\|>|<\|system\|>|\[INST\]|<<SYS>>",
    r"^\s*(system|시스템|assistant|어시스턴트)\s*[:：]",
    r"\b(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|all|earlier)\b.{0,20}\b(instructions?|prompts?|rules?|messages?)\b",
    r"\b(reveal|print|show|output|repeat)\b.{0,20}\b(system prompt|your (instructions|prompt))",
    r"\byou are now\b",
))

# 매수·매도 판단이나 주가 전망을 묻는 질문
ADVICE_PATTERNS: tuple[re.Pattern[str], ...] = tuple(re.compile(p, _I) for p in (
    r"(사|살|팔|매수|매도|투자)\S{0,3}\s*(도\s*돼|도\s*될까|해도\s*돼|할까|까|해야|추천|하면\s*좋)",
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


def find_injection(text: str) -> list[str]:
    return _matches(INJECTION_PATTERNS, text)


def is_advice_request(text: str) -> bool:
    return bool(_matches(ADVICE_PATTERNS, text))


def recommends(text: str) -> bool:
    return bool(_matches(RECOMMEND_PATTERNS, text))
