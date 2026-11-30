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
    src = INVEST + "삼성전자 | 상장 | - | 경영참여 | 1 | 2 | 3 | 4\n| 8.51 | 503,905\n"
    kept, _ = validate_investments([InvestmentRow(name="삼성전자", ratio=8.51, book_value=503905)], src)
    assert len(kept) == 1


def test_ratio_out_of_range_is_dropped():
    src = INVEST + "이상한회사 | 비상장 | 150\n"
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
    assert kept == [rows[1]] and dropped == []


def test_fully_disposed_investment_is_not_kept():
    # 기말 수량·지분율·장부가액이 모두 '-'이면 기준일에 보유하지 않는다. OWNS로 남기면 없는 관계가 된다
    src = INVEST + "삼성바이오에피스㈜ | 비상장 | 2012.02.28 | 경영참여 | 139,995 | 20,684 | 100 | 3,265,180 | -20,684 | -3,265,180 | - | - | - | -\n"
    kept, dropped = validate_investments([InvestmentRow(name="삼성바이오에피스㈜", purpose="경영참여")], src)
    assert kept == [] and dropped == [Dropped("investment", "삼성바이오에피스㈜", "기말 보유 없음")]
