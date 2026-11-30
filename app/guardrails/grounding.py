"""답변의 숫자가 근거에 있는지 본다. 평가(app/eval/metrics.py)와 같은 숫자 추출을 쓴다."""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation, localcontext

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_YEAR = re.compile(r"(19|20)\d\d")
_GROUPED_OR_PLAIN = re.compile(r"\d{1,3}(?:,\d{3})+(?![\d,])(?:\.\d+)?|\d+(?:\.\d+)?")
MAX_FLAGGED = 5


def extract_numbers(text: str) -> set[str]:
    """숫자 토큰(쉼표 제거)을 뽑는다. 한 자리 정수(목록 번호 등)는 버린다."""
    numbers = {m.replace(",", "") for m in _NUMBER.findall(text)}
    return {n for n in numbers if len(n) > 1 or not n.isdigit()}


def supported_numbers(texts: list[str]) -> set[str]:
    supported: set[str] = set()
    for text in texts:
        # 천 단위 쉼표(1,234,567)는 묶고 그 밖의 쉼표에서는 나눈다. 그래야 1,234,567이 234나 567의 근거가 되지 않고,
        # JSON 배열(188100,189300)이 수십 자리 숫자 하나로 붙지도 않는다.
        tokens = {t.replace(",", "") for t in _GROUPED_OR_PLAIN.findall(text)}
        # 2024.12.31 같은 날짜 안의 연도도 근거로 인정하려고 점으로 나눈 조각도 담는다.
        supported |= tokens | {part for t in tokens for part in t.split(".")}
    return supported


def _rounds_to(n: str, supported: set[str]) -> bool:
    """답의 소수(8.36)가 근거의 더 긴 소수(8.3586…)를 반올림한 값이면 근거가 있다고 본다."""
    places = len(n.split(".")[1])
    target = Decimal(n)
    step = Decimal(1).scaleb(-places)
    with localcontext() as ctx:
        # 정밀도(28자리)를 넘는 근거 숫자는 반올림 결과가 NaN이 되어 일치하지 않는 것으로 본다.
        ctx.traps[InvalidOperation] = False
        return any(
            "." in s and len(s.split(".")[1]) > places
            and Decimal(s).quantize(step, rounding=ROUND_HALF_UP) == target
            for s in supported
        )


def _financial(n: str) -> bool:
    """경고할 만한 숫자: 소수이거나 네 자리 이상(연도 제외)."""
    return "." in n or (len(n) >= 4 and not (len(n) == 4 and _YEAR.fullmatch(n)))


def flagged_numbers(answer: str, evidence: list[str], question: str) -> list[str]:
    """근거에도 질문에도 없는 금융 숫자. 답에 나온 순서대로, 최대 5개."""
    supported = supported_numbers([question, *evidence])
    out: list[str] = []
    for raw in _NUMBER.findall(answer):
        n = raw.replace(",", "")
        if n in out or n in supported or not _financial(n) or ("." in n and _rounds_to(n, supported)):
            continue
        out.append(n)
    return out[:MAX_FLAGGED]
