"""기업 이름 정규화. 보고서마다 다른 표기(㈜, (주), 주식회사, 한글·영문)를 한 키로 맞춘다."""
from __future__ import annotations

import re

from app.watchlist import WATCHLIST

_CORP_MARKERS = re.compile(r"\(주\)|㈜|\(유\)|주식회사")
# 표 셀에 붙는 주석: "(종목코드: 055550)", "(지배회사 : KB금융지주)", "(주1)", "주2)", "(*5)", "*1"
_NOTES = re.compile(r"\((?:종목코드|지배회사)[^)]*\)|\(주\d+\)|주\d+\)|\(\s*\*\d*\s*\)|\*\d*")
_NOISE = re.compile(r"[\s.,]")
_GROUP_SUFFIX = re.compile(r"(계열|그룹)$")

# 워치리스트 기업이 다른 기업 보고서에 적히는 표기. 키는 corp_code.
WATCHLIST_ALIASES: dict[str, list[str]] = {
    "00164779": ["에스케이하이닉스"],
    "01515323": ["엘지에너지솔루션"],
    "00401731": ["엘지전자"],
    "01596425": ["에스케이스퀘어"],
    "00266961": ["네이버"],
    "01390344": ["에이치디현대중공업"],
    "00382199": ["신한금융지주", "신한금융지주회사"],
    "00688996": ["케이비금융지주", "KB금융지주"],
    "01568413": ["에프앤에프"],
    "00105855": ["LS ELECTRIC"],
    "00126256": ["삼성생명보험"],
}


def clean_name(name: str) -> str:
    """표 셀의 주석을 뗀 표시용 이름."""
    return _NOTES.sub("", name).strip()


def name_key(name: str) -> str:
    return _NOISE.sub("", _CORP_MARKERS.sub("", clean_name(name))).lower()


# 같은 기업집단을 보고서마다 영문·한글로 다르게 적는다(SK하이닉스 "에스케이", LG전자 "LG").
_GROUP_ALIASES = {"sk": "에스케이", "엘지": "lg", "ls": "엘에스", "에이치디현대": "hd현대", "케이비금융": "kb금융", "naver": "네이버"}


def group_key(name: str) -> str:
    key = _GROUP_SUFFIX.sub("", name_key(name))
    return _GROUP_ALIASES.get(key, key)


_BY_KEY: dict[str, str] = {
    name_key(n): c.corp_code
    for c in WATCHLIST
    for n in [c.name, *WATCHLIST_ALIASES.get(c.corp_code, [])]
}


def watchlist_corp_code(name: str) -> str | None:
    """이름이 워치리스트 기업(별칭 포함)과 정확히 같으면 corp_code. 부분 일치는 보지 않는다."""
    return _BY_KEY.get(name_key(name))
