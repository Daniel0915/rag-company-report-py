"""바깥 자료(뉴스, 웹 검색, 외부 MCP 결과, 공시 청크) 속 지시문을 빼낸다. 간접 프롬프트 인젝션 대비."""
from __future__ import annotations

import re

from app.guardrails.rules import find_injection

NEUTRALIZED = "[지시문으로 보이는 문장을 뺐습니다]"
_SPLIT = re.compile(r"(\n|(?<=[.!?。])\s+)")


def sanitize_untrusted(text: str) -> tuple[str, int]:
    """지시문으로 보이는 문장만 바꾸고 나머지는 그대로 둔다. (정리한 텍스트, 바꾼 문장 수)."""
    if not text or not find_injection(text):
        return text, 0
    parts = _SPLIT.split(text)
    removed = 0
    for i, part in enumerate(parts):
        if part and not _SPLIT.fullmatch(part) and find_injection(part):
            parts[i] = NEUTRALIZED
            removed += 1
    return "".join(parts), removed
