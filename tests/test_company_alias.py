from app.company_alias import MARKET_ALIASES, normalize, resolve
from app.watchlist import find

def _codes(text):
    return [c.corp_code for c in resolve(text)[1]]

def test_alias_with_particle_is_replaced():
    assert normalize("삼전의 작년 영업이익은?") == "삼성전자의 작년 영업이익은?"
    assert normalize("하닉이랑 삼전 비교") == "SK하이닉스이랑 삼성전자 비교"
    assert _codes("하닉이랑 삼전 비교") == ["00164779", "00126380"]

def test_official_name_is_not_double_replaced():
    assert normalize("SK하이닉스 매출") == "SK하이닉스 매출"
    assert normalize("에스케이하이닉스 매출") == "에스케이하이닉스 매출"
    assert _codes("SK하이닉스와 하이닉스") == ["00164779"]

def test_longer_names_are_not_rewritten():
    for text in ["현대차증권 위탁", "삼성바이오에피스 지분", "하나금융투자 보고서", "네이버파이낸셜 지분"]:
        assert normalize(text) == text
    assert normalize("삼전기 실적") == "삼성전기 실적"

def test_alias_after_hangul_is_not_replaced():
    assert normalize("뉴삼전 이야기") == "뉴삼전 이야기"

def test_english_alias_ignores_case():
    assert normalize("lg엔솔 배터리") == "LG에너지솔루션 배터리"

def test_text_without_alias_is_unchanged():
    text = "작년 매출은 얼마야? 삼성 그룹 계열사는?"
    assert resolve(text) == (text, [])

def test_no_alias_maps_to_two_companies():
    seen = {}
    for code, aliases in MARKET_ALIASES.items():
        for a in aliases:
            assert seen.setdefault(a.lower(), code) == code

def test_disclosure_spellings_are_kept_but_counted():
    text = "삼성생명보험이랑 KB금융지주, 네이버"
    assert resolve(text) == (text, [find("00126256"), find("00688996"), find("00266961")])

def test_spaced_official_name_is_not_double_prefixed():
    for text in ["SK 하이닉스 매출", "SK-하이닉스 매출", "에스케이 하이닉스 매출", "LG 엔솔 배터리", "HD 현대중공업 수주", "현대 모비스 실적"]:
        assert normalize(text) == text
    assert _codes("SK 하이닉스 매출") == ["00164779"]

def test_common_particle_combinations_are_replaced():
    for suffix in ["에서는", "에서도", "이랑은", "에는", "한테", "만큼", "이야?", "이에요"]:
        assert normalize(f"삼전{suffix}") == f"삼성전자{suffix}"
