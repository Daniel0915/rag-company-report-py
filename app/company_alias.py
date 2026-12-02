"""질문 속 기업 별칭("삼전", "하닉")을 공식 이름으로 바꾼다.

LLM이 "삼성전자 = 삼전"을 알아도 "삼전 → 삼성전자"는 안정적으로 떠올리지 못한다(역전의 저주).
그래서 별칭 해석은 모델 기억이 아니라 이 고정 사전으로 한다. "삼성"처럼 여러 회사에 걸리는 말은 넣지 않는다.
"""
from __future__ import annotations

import re

from app.kg.names import WATCHLIST_ALIASES
from app.watchlist import WATCHLIST, WatchedCompany, find

# 시장에서 부르는 이름. 키는 corp_code. 공시식 표기는 WATCHLIST_ALIASES에 있다.
MARKET_ALIASES: dict[str, list[str]] = {
    "00126380": ["삼전"],
    "00164779": ["하이닉스", "하닉"],
    "00164742": ["현대차", "현차"],
    "01515323": ["LG엔솔", "엔솔"],
    "00877059": ["삼바", "삼성바이오"],
    "00126566": ["한화에어로"],
    "00159616": ["두산에너"],
    "00382199": ["신한금융"],
    "00164788": ["모비스"],
    "00547583": ["하나금융"],
    "00106641": ["기아차", "기아자동차"],
    "01390344": ["현대중공업"],
    "00105855": ["LS일렉트릭"],
    "00126371": ["삼전기"],
}


def _build_index() -> dict[str, tuple[str, bool]]:
    """이름(소문자) → (corp_code, 공식 이름으로 바꿀지). 공식 이름과 공시식 표기("삼성생명보험", "KB금융지주")는
    공시 원문에 그대로 적히는 말이라 바꾸지 않고 언급으로만 센다. 시장 별칭만 바꾼다."""
    index: dict[str, tuple[str, bool]] = {}
    for company in WATCHLIST:
        code = company.corp_code
        names = [(n, False) for n in [company.name, *WATCHLIST_ALIASES.get(code, [])]]
        names += [(n, True) for n in MARKET_ALIASES.get(code, [])]
        for name, rewrite in names:
            if index.setdefault(name.lower(), (code, rewrite))[0] != code:
                raise ValueError(f"모호한 별칭: {name}")
    return index


_INDEX = _build_index()
# 뒤에 붙어도 되는 조사. 조사 뒤에 한글이 더 이어지면("삼성바이오에피스") 다른 단어로 본다.
_PARTICLES = "이랑|이나|이고|이며|에서|에게|으로|까지|부터|보다|처럼|하고|은요|는요|이요|랑|과|와|이|가|은|는|을|를|의|도|만|에|로|요"
_NAMES = "|".join(re.escape(n) for n in sorted(_INDEX, key=len, reverse=True))
_PATTERN = re.compile(
    rf"(?<![가-힣A-Za-z0-9])({_NAMES})(?=$|[^가-힣A-Za-z0-9]|(?:{_PARTICLES})(?![가-힣]))",
    re.IGNORECASE,
)


def resolve(text: str) -> tuple[str, list[WatchedCompany]]:
    """시장 별칭을 공식 이름으로 바꾼 문장과, 언급된 워치리스트 기업(등장 순, 중복 없음)."""
    mentioned: list[WatchedCompany] = []

    def replace(match: re.Match) -> str:
        code, rewrite = _INDEX[match.group(1).lower()]
        company = find(code)
        if company not in mentioned:
            mentioned.append(company)
        return company.name if rewrite else match.group(1)

    return _PATTERN.sub(replace, text), mentioned


def normalize(text: str) -> str:
    return resolve(text)[0]
