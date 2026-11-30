"""LLM이 낸 행을 원문 표와 대조한다. 이름은 원문 셀과 같아야 하고, 숫자는 그 행에 있어야 한다."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, TypeVar

from app.kg.extract import AffiliateRow, InvestmentRow
from app.kg.names import name_key

NOT_IN_SOURCE = "원문에 없는 이름"
NUMBER_NOT_IN_ROW = "원문에 없는 숫자"
RATIO_OUT_OF_RANGE = "지분율 범위 밖"
DUPLICATE_ROW = "중복 행"
NOT_HELD_AT_YEAR_END = "기말 보유 없음"

_NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?")
_LETTER = re.compile(r"[가-힣A-Za-z]")

Kind = Literal["affiliate", "investment"]
Row = TypeVar("Row", AffiliateRow, InvestmentRow)


@dataclass(frozen=True)
class Dropped:
    kind: Kind
    name: str
    reason: str


def _row_ranges(name: str, lines: list[str]) -> list[list[str]]:
    """이름과 같은 셀이 있는 줄마다, 그 줄과 뒤에 이어지는 숫자만 있는 줄."""
    key = name_key(name)
    ranges = []
    for i, line in enumerate(lines):
        if any(name_key(cell) == key for cell in line.split("|")):
            j = i + 1
            while j < len(lines) and lines[j].strip() and not _LETTER.search(lines[j]):
                j += 1
            ranges.append(lines[i:j])
    return ranges


def _numbers(lines: list[str]) -> set[float]:
    return {float(m.replace(",", "")) for line in lines for m in _NUMBER.findall(line)}


def _dedupe(kind: Kind, rows: list[Row]) -> tuple[list[Row], list[Dropped]]:
    groups: dict[str, list[Row]] = {}
    for row in rows:
        groups.setdefault(name_key(row.name), []).append(row)
    kept: list[Row] = []
    dropped: list[Dropped] = []
    for same in groups.values():
        if all(r == same[0] for r in same):
            kept.append(same[0])
        else:
            dropped.extend(Dropped(kind, r.name, DUPLICATE_ROW) for r in same)
    return kept, dropped


def validate_affiliates(rows: list[AffiliateRow], source: str) -> tuple[list[AffiliateRow], list[Dropped]]:
    lines = source.splitlines()
    found = [r for r in rows if _row_ranges(r.name, lines)]
    dropped = [Dropped("affiliate", r.name, NOT_IN_SOURCE) for r in rows if r not in found]
    # 출자 행과 달리 계열 행은 겹쳐도 버리지 않는다. 소속이 사실이고, 상장·법인번호가 더 채워진 행을 남긴다.
    best: dict[str, AffiliateRow] = {}
    for r in found:
        key = name_key(r.name)
        if key not in best or _filled(r) > _filled(best[key]):
            best[key] = r
    return list(best.values()), dropped


def _filled(row: AffiliateRow) -> int:
    return (row.listed is not None) + (row.reg_no is not None)


def _investment_problem(row: InvestmentRow, lines: list[str]) -> str | None:
    ranges = _row_ranges(row.name, lines)
    if not ranges:
        return NOT_IN_SOURCE
    if row.shares is None and row.ratio is None and row.book_value is None:
        return NOT_HELD_AT_YEAR_END
    if row.ratio is not None and not 0 <= row.ratio <= 100:
        return RATIO_OUT_OF_RANGE
    values = [v for v in (row.shares, row.ratio, row.book_value) if v is not None]
    if not any(all(v in _numbers(r) for v in values) for r in ranges):
        return NUMBER_NOT_IN_ROW
    return None


def validate_investments(rows: list[InvestmentRow], source: str) -> tuple[list[InvestmentRow], list[Dropped]]:
    lines = source.splitlines()
    found: list[InvestmentRow] = []
    dropped: list[Dropped] = []
    for row in rows:
        problem = _investment_problem(row, lines)
        if problem:
            dropped.append(Dropped("investment", row.name, problem))
        else:
            found.append(row)
    kept, dups = _dedupe("investment", found)
    return kept, dropped + dups
