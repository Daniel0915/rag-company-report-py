from app.kg.names import group_key, name_key, watchlist_corp_code


def test_name_key_merges_corporate_suffix_forms():
    keys = {name_key(n) for n in ["(주)삼성전자", "삼성전자㈜", "삼성전자 주식회사", "주식회사 삼성전자", " 삼성전자 "]}
    assert keys == {"삼성전자"}


def test_name_key_lowercases_and_drops_punctuation_spaces():
    assert name_key("F&F VIETNAM CO.,LTD") == name_key("f&f vietnam co ltd")


def test_watchlist_alias_resolves_korean_spelling():
    assert watchlist_corp_code("에스케이하이닉스 주식회사") == "00164779"
    assert watchlist_corp_code("엘지에너지솔루션") == "01515323"
    assert watchlist_corp_code("(주)에프앤에프") == "01568413"
    assert watchlist_corp_code("삼성생명보험㈜") == "00126256"


def test_watchlist_match_is_exact_not_substring():
    assert watchlist_corp_code("삼성전자서비스㈜") is None
    assert watchlist_corp_code("(주)에프앤에프홀딩스") is None
    assert watchlist_corp_code("삼성전자우") is None


def test_group_key_ignores_group_suffix():
    # LG전자 보고서는 "LG", LG에너지솔루션 보고서는 "LG계열"로 같은 기업집단을 적는다
    assert group_key("LG") == group_key("LG계열") == group_key("LG 그룹")
    assert group_key("삼성") != group_key("삼성물산")


def test_financial_holding_full_names_resolve():
    assert watchlist_corp_code("㈜신한금융지주회사") == "00382199"
