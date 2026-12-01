"""LLM이 낸 행을 원문 표와 대조한다. 이름은 원문의 이름 칸과 같아야 하고, 숫자는 그 행의 기말잔액 칸과 같아야 한다."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, TypeVar

from app.kg.extract import AffiliateRow, InvestmentRow
from app.kg.names import group_key, name_key, split_share_class, watchlist_corp_code

NOT_IN_SOURCE = "원문에 없는 이름"
NUMBER_NOT_IN_ROW = "원문에 없는 숫자"
RATIO_OUT_OF_RANGE = "지분율 범위 밖"
DUPLICATE_ROW = "중복 행"
NOT_HELD_AT_YEAR_END = "기말 보유 없음"

_LETTER = re.compile(r"[가-힣A-Za-z]")
# 표의 머리글·구분 칸. 이름 칸에 있어도 회사가 아니다.
_TABLE_WORDS = {name_key(w) for w in ("상장", "비상장", "계", "합계", "소계", "기타", "법인명", "기업명", "회사명", "소재국")}
# 타법인출자 현황(상세)는 16칸이다: 법인명, 상장여부, 최초취득일자, 출자목적, 최초취득금액, 기초(수량·지분율·장부가액),
# 증가감소(수량·금액·평가손익), 기말(수량·지분율·장부가액), 총자산, 당기순손익.
_INVESTMENT_CELLS = 16
_YEAR_END = slice(11, 14)
# 국내 법인등록번호(13자리, 6-7자리)나 사업자등록번호(3-2-5자리). 해외 법인 칸에는 소재국, '-', '해외현지법인'이 온다.
_DOMESTIC_REG = re.compile(r"\d{6}-?\d{7}|\d{3}-\d{2}-\d{5}|\d{10}")

Kind = Literal["affiliate", "investment", "group"]
Row = TypeVar("Row", AffiliateRow, InvestmentRow)


@dataclass(frozen=True)
class Dropped:
    kind: Kind
    name: str
    reason: str


def _split(line: str) -> list[str]:
    return [c.strip() for c in line.split("|")]


def _table_rows(lines: list[str]) -> list[list[str]]:
    """행마다 칸 목록. 숫자만 있는 줄은 칸이 줄바꿈으로 쪼개진 것이라 앞 행에 붙인다."""
    rows: list[list[str]] = []
    for line in lines:
        if rows and line.strip() and not _LETTER.search(line):
            cells = _split(line)
            rows[-1].extend(cells[1:] if cells and cells[0] == "" else cells)
        else:
            rows.append(_split(line))
    return rows


def _number(cell: str) -> float | None:
    """'-'와 빈 칸은 값 없음. 숫자가 아닌 칸은 NaN이라 어떤 값과도 같지 않다."""
    if cell in ("-", ""):
        return None
    try:
        return float(cell.replace(",", ""))
    except ValueError:
        return float("nan")


def _is_company_name(name: str) -> bool:
    key = name_key(name)
    return bool(key) and key not in _TABLE_WORDS


def _holding_key(name: str) -> tuple[str, str | None]:
    """같은 회사의 같은 종류 주식이면 같은 보유다. 워치리스트 회사는 별칭과 공식 이름이 같은 키가 된다."""
    stem, share_class = split_share_class(name)
    return watchlist_corp_code(stem) or name_key(stem), share_class


def _dedupe(kind: Kind, rows: list[Row]) -> tuple[list[Row], list[Dropped]]:
    groups: dict[tuple[str, str | None], list[Row]] = {}
    for row in rows:
        groups.setdefault(_holding_key(row.name), []).append(row)
    kept: list[Row] = []
    dropped: list[Dropped] = []
    for same in groups.values():
        first = same[0].model_dump(exclude={"name"})
        if all(r.model_dump(exclude={"name"}) == first for r in same):
            kept.append(same[0])
        else:
            dropped.extend(Dropped(kind, r.name, DUPLICATE_ROW) for r in same)
    return kept, dropped


def validate_group_name(name: str | None, summary: str) -> tuple[str | None, list[Dropped]]:
    """기업집단 이름은 요약표의 한 칸과 같아야 한다. 아니면 계열 관계를 쓰지 않는다."""
    if name is None:
        return None, []
    cells = {group_key(c) for line in summary.splitlines() for c in _split(line) if c}
    if group_key(name) in cells:
        return name, []
    return None, [Dropped("group", name, NOT_IN_SOURCE)]


def validate_affiliates(rows: list[AffiliateRow], source: str) -> tuple[list[AffiliateRow], list[Dropped]]:
    # 계열회사 표는 모양이 여러 가지지만 이름은 늘 끝에서 두 번째 칸, 마지막 칸은 법인등록번호나 소재국이다.
    domestic_by_key: dict[str, bool] = {}
    for line in source.splitlines():
        cells = _split(line)
        if len(cells) >= 2 and _is_company_name(cells[-2]):
            key = name_key(cells[-2])
            domestic_by_key[key] = domestic_by_key.get(key, False) or bool(_DOMESTIC_REG.fullmatch(cells[-1]))
    found: list[AffiliateRow] = []
    dropped: list[Dropped] = []
    for r in rows:
        key = name_key(r.name)
        if _is_company_name(r.name) and key in domestic_by_key:
            found.append(r.model_copy(update={"domestic": domestic_by_key[key]}))
        else:
            dropped.append(Dropped("affiliate", r.name, NOT_IN_SOURCE))
    # 출자 행과 달리 계열 행은 겹쳐도 버리지 않는다. 소속이 사실이고, 상장·법인번호가 더 채워진 행을 남긴다.
    best: dict[str, AffiliateRow] = {}
    for r in found:
        key = name_key(r.name)
        if key not in best or _filled(r) > _filled(best[key]):
            best[key] = r
    return list(best.values()), dropped


def _filled(row: AffiliateRow) -> int:
    return (row.listed is not None) + (row.reg_no is not None)


def _check_investment(row: InvestmentRow, table: list[list[str]]) -> tuple[InvestmentRow | None, str | None]:
    """원문과 맞으면 (행, None), 아니면 (None, 이유). 원문 기말 칸이 비었는데 LLM이 채운 값은 비운다."""
    key = name_key(row.name)
    matches = [cells for cells in table if cells and name_key(cells[0]) == key] if _is_company_name(row.name) else []
    if not matches:
        return None, NOT_IN_SOURCE
    if row.ratio is not None and not 0 <= row.ratio <= 100:
        return None, RATIO_OUT_OF_RANGE
    year_ends = [[_number(c) for c in cells[_YEAR_END]] for cells in matches if len(cells) == _INVESTMENT_CELLS]
    if year_ends and all(v is None for end in year_ends for v in end):
        return None, NOT_HELD_AT_YEAR_END
    fields = ("shares", "ratio", "book_value")
    for end in year_ends:
        values = [getattr(row, f) for f in fields]
        if any(v is not None and e is not None and v != e for v, e in zip(values, end)):
            continue  # 원문 숫자와 다르다: 다른 열 값이거나 뒤바뀐 칸
        cleared = {f: None for f, v, e in zip(fields, values, end) if v is not None and e is None}
        if any(getattr(row, f) is not None for f in fields if f not in cleared):
            return row.model_copy(update=cleared), None
    return None, NUMBER_NOT_IN_ROW


def validate_investments(rows: list[InvestmentRow], source: str) -> tuple[list[InvestmentRow], list[Dropped]]:
    table = _table_rows(source.splitlines())
    found: list[InvestmentRow] = []
    dropped: list[Dropped] = []
    for row in rows:
        checked, problem = _check_investment(row, table)
        if checked is None:
            dropped.append(Dropped("investment", row.name, problem))
        else:
            found.append(checked)
    kept, dups = _dedupe("investment", found)
    return kept, dropped + dups
