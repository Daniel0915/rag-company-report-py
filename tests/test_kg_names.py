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


def test_cell_notes_are_not_part_of_the_name():
    from app.kg.names import clean_name

    assert name_key("LS메탈㈜(*5)") == name_key("LS메탈㈜") == name_key("LS메탈㈜*1")
    assert clean_name("㈜신한금융지주회사(종목코드: 055550) 주2)") == "㈜신한금융지주회사"
    assert clean_name("LS메탈㈜(*5)") == "LS메탈㈜"


def test_parenthesized_footnotes_and_parent_prefix_are_notes():
    from app.kg.names import clean_name

    assert clean_name("한국경제신문 (주1)(주4)") == "한국경제신문"
    assert clean_name("핀크(주3)") == "핀크"
    assert clean_name("(지배회사 : KB금융지주) KB국민은행") == "KB국민은행"
    assert name_key("(주)삼성전자") == "삼성전자"  # 회사 표시 (주)는 주석이 아니다


def test_group_key_merges_korean_and_english_spellings():
    assert group_key("SK") == group_key("에스케이")
    assert group_key("LG") == group_key("엘지")
    assert group_key("(주)엘에스") == group_key("LS")
