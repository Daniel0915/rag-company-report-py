"""바깥 자료(뉴스, 웹 검색, 외부 MCP 결과, 공시 청크) 속 지시문을 빼낸다. 간접 프롬프트 인젝션 대비."""
from __future__ import annotations

import json
import re

from app.guardrails.rules import find_injection

NEUTRALIZED = "[지시문으로 보이는 문장을 뺐습니다]"
# 문장 끝, 줄바꿈, 표의 칸(" | "), 쉼표 뒤에서 나눈다. 한 줄짜리 표나 긴 문장에서 걸린 조각만 바꾸기 위해서다.
_SPLIT = re.compile(r"(\n|(?<=[.!?。])\s+|\s\|\s|(?<=,)\s+)")


def _clean_text(text: str) -> tuple[str, int]:
    if not text or not find_injection(text, content=True):
        return text, 0
    parts = _SPLIT.split(text)
    removed = 0
    for i, part in enumerate(parts):
        if part and not _SPLIT.fullmatch(part) and find_injection(part, content=True):
            parts[i] = NEUTRALIZED
            removed += 1
    return "".join(parts), removed


def _clean_json(value: object) -> tuple[object, int]:
    if isinstance(value, str):
        return _clean_text(value)
    if isinstance(value, list):
        out, total = [], 0
        for item in value:
            cleaned, n = _clean_json(item)
            out.append(cleaned)
            total += n
        return out, total
    if isinstance(value, dict):
        out_d, total = {}, 0
        for key, item in value.items():
            cleaned, n = _clean_json(item)
            out_d[key] = cleaned
            total += n
        return out_d, total
    return value, 0


def sanitize_untrusted(text: str) -> tuple[str, int]:
    """지시문으로 보이는 조각만 바꾸고 나머지는 그대로 둔다. (정리한 텍스트, 바꾼 조각 수).
    도구 결과처럼 JSON이면 문자열 값마다 따로 본다(한 줄 JSON이 통째로 지워지지 않게)."""
    if not text or not find_injection(text, content=True):
        return text, 0
    stripped = text.strip()
    if stripped[:1] in "[{":
        try:
            data = json.loads(stripped)
        except ValueError:
            pass
        else:
            cleaned, removed = _clean_json(data)
            return json.dumps(cleaned, ensure_ascii=False, separators=(",", ":")), removed
    return _clean_text(text)
