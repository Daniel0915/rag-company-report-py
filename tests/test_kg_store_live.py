"""실제 Neo4j에 TEST·테스트 이름의 노드만 쓰고 지운다. RUN_NEO4J_LIVE=1일 때만 돈다."""
import os

import pytest
from neo4j import GraphDatabase

from app.config import get_settings
from app.kg.extract import AffiliateRow, GroupExtraction, InvestmentExtraction, InvestmentRow
from app.kg.store import CompanyKgStore
from app.watchlist import WatchedCompany

pytestmark = pytest.mark.skipif(os.environ.get("RUN_NEO4J_LIVE") != "1", reason="RUN_NEO4J_LIVE=1일 때만")

HOLD = WatchedCompany("테스트지주", "TEST0001", "")
OTHER = WatchedCompany("테스트계열", "TEST0002", "")

_CLEANUP = """
MATCH (n) WHERE (n:Company AND (n.corp_code STARTS WITH 'TEST' OR n.name_key STARTS WITH '테스트'))
   OR (n:BusinessGroup AND n.name_key STARTS WITH '테스트')
   OR (n:Report AND n.rcept_no STARTS WITH 'TEST')
DETACH DELETE n
"""


@pytest.fixture
def driver():
    s = get_settings()
    d = GraphDatabase.driver(s.neo4j_uri, auth=(s.neo4j_username, s.neo4j_password))
    d.execute_query(_CLEANUP)
    yield d
    d.execute_query(_CLEANUP)
    d.close()


@pytest.fixture
def store(driver):
    s = CompanyKgStore(driver)
    s.ensure_schema()
    return s


def _group(*names, group="테스트그룹"):
    return GroupExtraction(group_name=group, as_of="2025-12-31", affiliates=[AffiliateRow(name=n, listed=False) for n in names])


def _inv(*pairs):
    return InvestmentExtraction(as_of="2025-12-31", rows=[InvestmentRow(name=n, ratio=r, purpose="경영참여") for n, r in pairs])


def _count(driver, query, **params):
    return driver.execute_query(query, **params).records[0][0]


def test_replace_writes_owns_and_members(store, driver):
    stats = store.replace_company_relations(
        HOLD, "TESTR1", _group("(주)테스트지주", "테스트자회사", "테스트손자"), _inv(("테스트자회사", 60.0), ("테스트투자처", 5.5))
    )
    assert stats.owns == 2 and stats.members == 3
    ratio = _count(driver, "MATCH (:Company {corp_code:'TEST0001'})-[r:OWNS]->(:Company {name_key:'테스트투자처'}) RETURN r.ratio")
    assert ratio == 5.5
    # 자기 자신 행은 기존 회사 노드에 붙는다
    assert _count(driver, "MATCH (:Company {corp_code:'TEST0001'})-[:MEMBER_OF]->(:BusinessGroup {name_key:'테스트'}) RETURN count(*)") == 1


def test_rerun_is_idempotent(store, driver):
    args = (HOLD, "TESTR1", _group("테스트자회사"), _inv(("테스트자회사", 60.0)))
    store.replace_company_relations(*args)
    store.replace_company_relations(*args)
    assert _count(driver, "MATCH (:Company {corp_code:'TEST0001'})-[r:OWNS]->() RETURN count(r)") == 1
    assert _count(driver, "MATCH (:Company {name_key:'테스트자회사'})-[m:MEMBER_OF]->() RETURN count(m)") == 1


def test_rerun_removes_only_this_reports_support(store, driver):
    store.replace_company_relations(HOLD, "TESTR1", _group("테스트자회사"), _inv())
    store.replace_company_relations(OTHER, "TESTR2", _group("테스트자회사"), _inv())
    store.replace_company_relations(HOLD, "TESTR1", _group("테스트손자"), _inv())
    sources = _count(driver, "MATCH (:Company {name_key:'테스트자회사'})-[m:MEMBER_OF]->() RETURN m.rcept_nos")
    assert sources == ["TESTR2"]


def test_newer_report_replaces_older_support(store, driver):
    store.replace_company_relations(HOLD, "TESTR1", _group("테스트자회사"), _inv())
    store.replace_company_relations(HOLD, "TESTR3", _group("테스트손자"), _inv())
    assert _count(driver, "MATCH (c:Company {name_key:'테스트자회사'}) RETURN count(c)") == 0


def test_orphan_non_watchlist_company_is_removed(store, driver):
    store.replace_company_relations(HOLD, "TESTR1", _group(), _inv(("테스트옛투자처", 10.0)))
    stats = store.replace_company_relations(HOLD, "TESTR1", _group(), _inv(("테스트새투자처", 10.0)))
    assert stats.removed_nodes >= 1
    assert _count(driver, "MATCH (c:Company {name_key:'테스트옛투자처'}) RETURN count(c)") == 0


def test_group_name_variants_share_one_group(store, driver):
    store.replace_company_relations(HOLD, "TESTR1", _group("테스트자회사", group="테스트"), _inv())
    store.replace_company_relations(OTHER, "TESTR2", _group("테스트손자", group="테스트계열"), _inv())
    assert _count(driver, "MATCH (g:BusinessGroup {name_key:'테스트'})<-[:MEMBER_OF]-(c) RETURN count(c)") == 2


def test_business_reports_newest_first_including_corrections(store, driver):
    driver.execute_query(
        """MERGE (c:Company {corp_code:'TEST0001'})
        CREATE (:Report {rcept_no:'TEST01', report_nm:'사업보고서 (2024.12)', rcept_dt:'20250310'})-[:FILED_BY]->(c)
        CREATE (:Report {rcept_no:'TEST02', report_nm:'[기재정정]사업보고서 (2024.12)', rcept_dt:'20250501'})-[:FILED_BY]->(c)
        CREATE (:Report {rcept_no:'TEST03', report_nm:'반기보고서 (2025.06)', rcept_dt:'20250814'})-[:FILED_BY]->(c)"""
    )
    assert store.business_reports("TEST0001") == ["TEST02", "TEST01"]
    assert store.business_reports("TEST9999") == []


def test_member_of_keeps_domestic_flag(store, driver):
    group = GroupExtraction(group_name="테스트그룹", as_of="2025-12-31", affiliates=[
        AffiliateRow(name="테스트국내", domestic=True), AffiliateRow(name="테스트해외", domestic=False)])
    store.replace_company_relations(HOLD, "TESTR1", group, _inv())
    rows = driver.execute_query("MATCH (c:Company)-[m:MEMBER_OF]->() WHERE c.name_key STARTS WITH '테스트' RETURN c.name_key AS k, m.domestic AS d").records
    assert {r["k"]: r["d"] for r in rows} == {"테스트국내": True, "테스트해외": False}


def test_other_report_without_listed_keeps_known_listed(store, driver):
    store.replace_company_relations(HOLD, "TESTR1", GroupExtraction(group_name="테스트그룹", affiliates=[AffiliateRow(name="테스트자회사", listed=True)]), _inv())
    store.replace_company_relations(OTHER, "TESTR2", GroupExtraction(group_name="테스트그룹", affiliates=[AffiliateRow(name="테스트자회사")]), _inv())
    assert _count(driver, "MATCH (:Company {name_key:'테스트자회사'})-[m:MEMBER_OF]->() RETURN m.listed") is True


def test_preferred_shares_are_a_second_owns_to_the_same_company(store, driver):
    store.replace_company_relations(HOLD, "TESTR1", _group(), _inv(("테스트자회사", 60.0), ("테스트자회사(우선주)", 5.0)))
    rows = driver.execute_query("MATCH (:Company {corp_code:'TEST0001'})-[r:OWNS]->(c) RETURN c.name_key AS k, r.share_class AS s, r.ratio AS ratio").records
    assert sorted(((r["k"], r["s"], r["ratio"]) for r in rows), key=str) == sorted([("테스트자회사", None, 60.0), ("테스트자회사", "우선주", 5.0)], key=str)
