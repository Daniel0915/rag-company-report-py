from app.kg.extract import AffiliateRow, InvestmentRow
from app.kg.validate import Dropped, validate_affiliates, validate_investments
from kg_samples import INVEST


def test_row_matching_source_is_kept():
    kept, dropped = validate_investments([InvestmentRow(name="에프앤에프차이나", ratio=100, book_value=4682)], INVEST)
    assert len(kept) == 1 and dropped == []


def test_invented_name_is_dropped():
    _, dropped = validate_investments([InvestmentRow(name="없는회사", ratio=10)], INVEST)
    assert dropped == [Dropped("investment", "없는회사", "원문에 없는 이름")]


def test_partial_cell_name_is_dropped():
    _, dropped = validate_investments([InvestmentRow(name="에프앤에프", ratio=100)], INVEST)
    assert dropped[0].reason == "원문에 없는 이름"


def test_number_not_in_that_row_is_dropped():
    # 2,888은 원문에 있지만 FNF HONGKONG 행의 값이다
    _, dropped = validate_investments([InvestmentRow(name="에프앤에프차이나", book_value=2888)], INVEST)
    assert dropped[0].reason == "원문에 없는 숫자"


def test_number_on_continuation_line_counts():
    src = INVEST + "삼성전자 | 상장 | 1988.09.01 | 경영참여 | 1 | 508,157 | 8.51 | 400,000 | - | - | 103,905 | 508,157\n| 8.51 | 503,905 | 1,000 | 10\n"
    kept, _ = validate_investments([InvestmentRow(name="삼성전자", shares=508157, ratio=8.51, book_value=503905)], src)
    assert len(kept) == 1


def test_ratio_out_of_range_is_dropped():
    src = INVEST + "이상한회사 | 비상장 | 2020.01.01 | 경영참여 | 1 | - | - | - | - | - | - | 1 | 150 | 1 | 1 | 1\n"
    _, dropped = validate_investments([InvestmentRow(name="이상한회사", ratio=150)], src)
    assert dropped[0].reason == "지분율 범위 밖"


def test_identical_duplicates_merge_conflicting_duplicates_drop_both():
    a = InvestmentRow(name="에프앤에프차이나", ratio=100)
    assert len(validate_investments([a, a], INVEST)[0]) == 1
    b = InvestmentRow(name="에프앤에프차이나", ratio=100, book_value=4682)  # 둘 다 원문과 맞지만 서로 다르다
    kept, dropped = validate_investments([a, b], INVEST)
    assert kept == [] and {d.reason for d in dropped} == {"중복 행"}


def test_affiliate_name_must_be_a_cell():
    src = "상장 | 2 | (주)에프앤에프홀딩스 | 110111-0126783\n"
    kept, dropped = validate_affiliates([AffiliateRow(name="(주)에프앤에프홀딩스"), AffiliateRow(name="에프앤에프")], src)
    assert [r.name for r in kept] == ["(주)에프앤에프홀딩스"]
    assert dropped == [Dropped("affiliate", "에프앤에프", "원문에 없는 이름")]


def test_cell_notes_like_stock_code_and_footnote_are_ignored():
    src = "상장 | 2 | ㈜신한금융지주회사(종목코드: 055550) 주2) | 104-81-64625\n하나금융지주(종목코드 : 086790) | 110111\n"
    kept, dropped = validate_affiliates([AffiliateRow(name="㈜신한금융지주회사"), AffiliateRow(name="하나금융지주")], src)
    assert len(kept) == 2 and dropped == []


def test_conflicting_affiliate_duplicates_merge_into_the_fullest_row():
    # 계열 소속은 사실이고 상장·법인번호는 부가 정보다. 다르게 두 번 나와도 소속 하나로 합친다
    src = "상장 | 12 | (주)한화 | 110111-0002959\n"
    rows = [AffiliateRow(name="(주)한화"), AffiliateRow(name="(주)한화", listed=True, reg_no="110111-0002959")]
    kept, dropped = validate_affiliates(rows, src)
    assert kept == [rows[1].model_copy(update={"domestic": True})] and dropped == []


def test_fully_disposed_investment_is_not_kept():
    # 기말 수량·지분율·장부가액이 모두 '-'이면 기준일에 보유하지 않는다. OWNS로 남기면 없는 관계가 된다
    src = INVEST + "삼성바이오에피스㈜ | 비상장 | 2012.02.28 | 경영참여 | 139,995 | 20,684 | 100 | 3,265,180 | -20,684 | -3,265,180 | - | - | - | - | 1,000 | 10\n"
    kept, dropped = validate_investments([InvestmentRow(name="삼성바이오에피스㈜", purpose="경영참여")], src)
    assert kept == [] and dropped == [Dropped("investment", "삼성바이오에피스㈜", "기말 보유 없음")]


# 출자 표는 16칸이고 기말잔액은 12~14번째 칸(수량·지분율·장부가액)이다
MOBIS = "현대모비스 | 상장 | 2000.01.01 | 경영참여 | 1 | 17,000 | 17.66 | 1,000 | 300 | 200 | - | 17,300 | 18.10 | 1,200 | 9,000 | 100\n"


def test_beginning_balance_values_are_rejected():
    _, dropped = validate_investments([InvestmentRow(name="현대모비스", shares=17000, ratio=17.66, book_value=1000)], INVEST + MOBIS)
    assert dropped == [Dropped("investment", "현대모비스", "원문에 없는 숫자")]


def test_year_end_values_are_kept():
    kept, _ = validate_investments([InvestmentRow(name="현대모비스", shares=17300, ratio=18.10, book_value=1200)], INVEST + MOBIS)
    assert len(kept) == 1


def test_swapped_shares_and_book_value_are_rejected():
    # 실제 추출에서 수량과 장부가액이 뒤바뀐 행이 지분율만 맞아 통과했다(현대자동차→Uveye)
    _, dropped = validate_investments([InvestmentRow(name="현대모비스", shares=1200, ratio=18.10, book_value=17300)], INVEST + MOBIS)
    assert dropped[0].reason == "원문에 없는 숫자"


def test_number_matching_only_a_date_fragment_is_rejected():
    # 3은 최초취득일자 2005.08.03 안에만 있다
    _, dropped = validate_investments([InvestmentRow(name="에프앤에프차이나", ratio=3.0)], INVEST)
    assert dropped[0].reason == "원문에 없는 숫자"


def test_table_words_are_not_companies():
    src = INVEST + "합계 | - | - | - | 1 | - | - | - | - | - | - | - | - | 7,570 | - | -\n"
    rows = [InvestmentRow(name=n, book_value=7570) for n in ("합계", "상장", "경영참여")]
    _, dropped = validate_investments(rows, src)
    assert {d.reason for d in dropped} == {"원문에 없는 이름"} and len(dropped) == 3


def test_disposal_is_read_from_source_not_from_llm_nulls():
    # LLM이 기초 값을 옮겨도 원문 기말 칸이 모두 '-'이면 보유하지 않는 것이다
    src = INVEST + "처분회사 | 비상장 | 2012.02.28 | 경영참여 | 1 | 20,684 | 100 | 3,265 | -20,684 | -3,265 | - | - | - | - | 1,000 | 10\n"
    _, dropped = validate_investments([InvestmentRow(name="처분회사", shares=20684, ratio=100, book_value=3265)], src)
    assert dropped == [Dropped("investment", "처분회사", "기말 보유 없음")]


AFFIL = (
    "상장여부 | 회사수 | 기업명 | 법인등록번호\n"
    "상장 | 18 | 삼성물산(주) | 1101110015762\n"
    "신한은행 | 202-81-02637\n"
    "상장여부 | 번호 | 회사명 | 소재국\n"
    "비상장 | 1 | SAMOO AUSTIN INC | USA\n"
    "SK AX Beijing Co., Ltd. | -\n"
    "아메리카신한은행 | 해외현지법인\n"
)


def test_affiliate_name_must_be_the_company_column():
    rows = [AffiliateRow(name=n) for n in ("삼성물산(주)", "상장", "회사명", "USA")]
    kept, dropped = validate_affiliates(rows, AFFIL)
    assert [r.name for r in kept] == ["삼성물산(주)"] and {d.name for d in dropped} == {"상장", "회사명", "USA"}


def test_affiliate_domestic_flag_comes_from_registration_number():
    names = ["삼성물산(주)", "신한은행", "SAMOO AUSTIN INC", "SK AX Beijing Co., Ltd.", "아메리카신한은행"]
    kept, _ = validate_affiliates([AffiliateRow(name=n, domestic=True) for n in names], AFFIL)
    assert {r.name: r.domestic for r in kept} == {
        "삼성물산(주)": True, "신한은행": True, "SAMOO AUSTIN INC": False, "SK AX Beijing Co., Ltd.": False, "아메리카신한은행": False,
    }


SUMMARY = "기업집단의 명칭 | 계열회사의 수\n상장 | 비상장 | 계\n에스케이 | 20 | 731 | 751\n"


def test_group_name_must_be_a_summary_cell():
    from app.kg.validate import validate_group_name

    assert validate_group_name("SK", SUMMARY) == ("SK", [])  # SK와 에스케이는 같은 기업집단 키
    assert validate_group_name("삼성", SUMMARY) == (None, [Dropped("group", "삼성", "원문에 없는 이름")])
    assert validate_group_name(None, SUMMARY) == (None, [])


def test_value_put_into_blank_year_end_cell_is_cleared_not_dropped():
    # 삼성전자→SEEG: 기말 수량 칸은 '-'인데 LLM이 지분율 0.1을 수량에도 넣었다. 원문대로 비우고 행은 남긴다
    src = INVEST + "SEEG | 비상장 | 2010.01.01 | 경영참여 | 39 | - | 0.1 | 39 | - | - | - | - | 0.1 | 39 | 1,426,155 | 156,279\n"
    kept, dropped = validate_investments([InvestmentRow(name="SEEG", shares=0.1, ratio=0.1, book_value=39)], src)
    assert dropped == [] and kept == [InvestmentRow(name="SEEG", shares=None, ratio=0.1, book_value=39)]
