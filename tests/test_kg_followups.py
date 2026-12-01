"""최종 검토에서 미뤘던 작은 문제들."""
from app.kg.extract import GROUP_SYSTEM_PROMPT, InvestmentRow
from app.kg.names import name_key, split_share_class
from app.kg.store import _node_row
from app.kg.validate import validate_investments
from app.watchlist import BY_CORP_CODE
from kg_samples import INVEST

LIFE = BY_CORP_CODE["00126256"]  # 삼성생명


def test_name_key_handles_spaced_and_fullwidth_corp_markers():
    assert name_key("삼성전자 ( 주 )") == name_key("삼성전자（주）") == name_key("삼성전자㈜") == "삼성전자"


def test_preferred_share_rows_split_into_company_and_class():
    assert split_share_class("Tekion(우선주)") == ("Tekion", "우선주")
    assert split_share_class("두산퓨얼셀㈜ 우선주2") == ("두산퓨얼셀㈜", "우선주")
    assert split_share_class("두산건설㈜ 상환전환우선주(주2,3)") == ("두산건설㈜", "우선주")
    assert split_share_class("삼성전자우") == ("삼성전자", "우선주")


def test_names_merely_ending_in_u_are_not_preferred_shares():
    # 끝의 '우'는 워치리스트 회사 이름 뒤일 때만 우선주다
    assert split_share_class("스노우") == ("스노우", None)
    assert split_share_class("버추얼플로우") == ("버추얼플로우", None)


def test_watchlist_node_keeps_official_name_key_whatever_the_spelling():
    row = _node_row(LIFE, "에스케이하이닉스 주식회사")
    assert row["corp_code"] == "00164779" and row["name_key"] == name_key("SK하이닉스")


def test_preferred_share_row_points_at_the_company_with_share_class():
    row = _node_row(LIFE, "삼성전자우", ratio=0.01)
    assert row["corp_code"] == "00126380" and row["share_class"] == "우선주"
    assert _node_row(LIFE, "삼성전자", ratio=8.51)["share_class"] is None


def _inv_row(name, shares, ratio, bv):
    return f"{name} | 상장 | 2000.01.01 | 경영참여 | 1 | - | - | - | - | - | - | {shares} | {ratio} | {bv} | 1 | 1\n"


def test_alias_and_official_rows_of_one_company_are_one_holding():
    src = INVEST + _inv_row("에스케이하이닉스", "10", "20.1", "30") + _inv_row("SK하이닉스", "10", "20.1", "30")
    rows = [InvestmentRow(name="에스케이하이닉스", shares=10, ratio=20.1, book_value=30),
            InvestmentRow(name="SK하이닉스", shares=10, ratio=20.1, book_value=30)]
    kept, dropped = validate_investments(rows, src)
    assert len(kept) == 1 and dropped == []


def test_common_and_preferred_rows_are_not_duplicates():
    src = INVEST + _inv_row("삼성전자", "10", "8.51", "30") + _inv_row("삼성전자우", "1", "0.01", "2")
    rows = [InvestmentRow(name="삼성전자", shares=10, ratio=8.51, book_value=30),
            InvestmentRow(name="삼성전자우", shares=1, ratio=0.01, book_value=2)]
    kept, dropped = validate_investments(rows, src)
    assert len(kept) == 2 and dropped == []


def test_group_prompt_asks_for_overseas_affiliate_tables_too():
    # HD현대중공업 보고서의 "나. 해외법인" 표를 LLM이 두 번 다 건너뛰었다
    assert "해외" in GROUP_SYSTEM_PROMPT


def test_graph_schema_explains_share_class():
    from app.agent.tools import GRAPH_SCHEMA_TEXT

    assert "share_class" in GRAPH_SCHEMA_TEXT and "우선주" in GRAPH_SCHEMA_TEXT
