"""기업 관계 그래프(OWNS, MEMBER_OF)를 Neo4j에 쓰고 정리한다. 기업 1곳의 결과는 한 트랜잭션으로 바꾼다."""
from __future__ import annotations

from dataclasses import dataclass

from neo4j import Driver, ManagedTransaction

from app.kg.extract import GroupExtraction, InvestmentExtraction
from app.kg.names import clean_name, group_key, name_key, split_share_class, watchlist_corp_code
from app.watchlist import BY_CORP_CODE, WATCHLIST, WatchedCompany

_WATCHLIST_CODES = [c.corp_code for c in WATCHLIST]

_BUSINESS_REPORTS = """
MATCH (r:Report)-[:FILED_BY]->(:Company {corp_code: $corp_code})
WHERE r.report_nm STARTS WITH '사업보고서' OR r.report_nm CONTAINS ']사업보고서'
RETURN r.rcept_no AS rcept_no ORDER BY r.rcept_dt DESC, r.rcept_no DESC LIMIT 3
"""

_OWNER = """
MERGE (o:Company {corp_code: $corp_code})
  ON CREATE SET o.name = $name, o.stock_code = $stock_code
SET o.name_key = $name_key
WITH o, o.kg_rcept_no AS previous
OPTIONAL MATCH (o)-[r:OWNS]->()
DELETE r
WITH DISTINCT o, [x IN [previous, $rcept_no] WHERE x IS NOT NULL] AS stale
SET o.kg_rcept_no = $rcept_no
WITH stale
MATCH ()-[m:MEMBER_OF]->()
WHERE any(x IN m.rcept_nos WHERE x IN stale)
SET m.rcept_nos = [x IN m.rcept_nos WHERE NOT x IN stale]
WITH m WHERE size(m.rcept_nos) = 0
DELETE m
"""

# 행마다 노드를 찾거나 만든다. 워치리스트·대상 기업은 corp_code로, 그 밖은 name_key로 맞춘다.
_NODES = """
UNWIND $rows AS row
CALL {
  WITH row
  WITH row WHERE row.corp_code IS NOT NULL
  MERGE (c:Company {corp_code: row.corp_code})
    ON CREATE SET c.name = row.name
  SET c.name_key = row.name_key
  RETURN c
  UNION
  WITH row
  WITH row WHERE row.corp_code IS NULL
  MERGE (c:Company {name_key: row.name_key})
    ON CREATE SET c.name = row.name
  SET c.reg_no = coalesce(c.reg_no, row.reg_no)
  RETURN c
}
WITH row, c
"""

_MEMBERS = _NODES + """
MERGE (g:BusinessGroup {name_key: $group_key})
  ON CREATE SET g.name = $group_name
MERGE (c)-[m:MEMBER_OF]->(g)
SET m.rcept_nos = coalesce(m.rcept_nos, []) + CASE WHEN $rcept_no IN coalesce(m.rcept_nos, []) THEN [] ELSE [$rcept_no] END,
    m.as_of = CASE WHEN m.as_of IS NULL OR $as_of > m.as_of THEN $as_of ELSE m.as_of END,
    m.listed = coalesce(row.listed, m.listed),
    m.domestic = row.domestic
RETURN count(m) AS n
"""

_OWNS = _NODES + """
MATCH (o:Company {corp_code: $owner})
WHERE o <> c
CREATE (o)-[r:OWNS {ratio: row.ratio, shares: row.shares, book_value: row.book_value,
                    purpose: row.purpose, share_class: row.share_class, as_of: $as_of, rcept_no: $rcept_no}]->(c)
RETURN count(r) AS n
"""

_ORPHANS = """
CALL { MATCH (c:Company) WHERE c.corp_code IS NULL AND NOT (c)--() DELETE c RETURN count(*) AS a }
CALL { MATCH (g:BusinessGroup) WHERE NOT (g)--() DELETE g RETURN count(*) AS b }
RETURN a + b AS n
"""


@dataclass(frozen=True)
class WriteStats:
    owns: int
    members: int
    removed_nodes: int


def _node_row(owner: WatchedCompany, name: str, **extra) -> dict:
    """우선주 행은 그 회사 노드를 가리키고 share_class로 구분한다. 워치리스트 노드의 name_key는 공식 이름에서 만든다."""
    stem, share_class = split_share_class(name)
    key = name_key(stem)
    code = owner.corp_code if key == name_key(owner.name) else watchlist_corp_code(stem)
    official = BY_CORP_CODE[code].name if code in BY_CORP_CODE else (owner.name if code == owner.corp_code else clean_name(stem))
    if code:
        key = name_key(official)
    return {"corp_code": code, "name": official, "name_key": key, "reg_no": None, "share_class": share_class, **extra}


class CompanyKgStore:
    def __init__(self, driver: Driver) -> None:
        self._driver = driver

    def ensure_schema(self) -> None:
        self._driver.execute_query("CREATE INDEX company_name_key IF NOT EXISTS FOR (c:Company) ON (c.name_key)")
        self._driver.execute_query("CREATE INDEX business_group_name_key IF NOT EXISTS FOR (g:BusinessGroup) ON (g.name_key)")

    def business_reports(self, corp_code: str) -> list[str]:
        """최신 사업보고서(정정 포함)부터 최대 3건. 최신 건에 원문 파일이 없을 때 다음 건을 쓰려는 것이다."""
        records = self._driver.execute_query(_BUSINESS_REPORTS, corp_code=corp_code).records
        return [r["rcept_no"] for r in records]

    def replace_company_relations(
        self, company: WatchedCompany, rcept_no: str, group: GroupExtraction, investments: InvestmentExtraction
    ) -> WriteStats:
        members = [_node_row(company, a.name, reg_no=a.reg_no, listed=a.listed, domestic=a.domestic) for a in group.affiliates]
        owns = [
            _node_row(company, r.name, ratio=r.ratio, shares=r.shares, book_value=r.book_value, purpose=r.purpose)
            for r in investments.rows
        ]

        def work(tx: ManagedTransaction) -> WriteStats:
            tx.run(_OWNER, corp_code=company.corp_code, name=company.name, stock_code=company.stock_code,
                   name_key=name_key(company.name), rcept_no=rcept_no).consume()
            n_members = 0
            if group.group_name and members:
                n_members = tx.run(_MEMBERS, rows=members, group_key=group_key(group.group_name),
                                   group_name=group.group_name, rcept_no=rcept_no, as_of=group.as_of).single()["n"]
            n_owns = tx.run(_OWNS, rows=owns, owner=company.corp_code, rcept_no=rcept_no,
                            as_of=investments.as_of).single()["n"] if owns else 0
            removed = tx.run(_ORPHANS).single()["n"]
            return WriteStats(owns=n_owns, members=n_members, removed_nodes=removed)

        with self._driver.session() as session:
            return session.execute_write(work)

    def watchlist_owns(self) -> list[tuple[str, str, float | None]]:
        records = self._driver.execute_query(
            "MATCH (a:Company)-[r:OWNS]->(b:Company) WHERE a.corp_code IN $codes AND b.corp_code IN $codes AND r.share_class IS NULL "
            "RETURN a.corp_code AS a, b.corp_code AS b, r.ratio AS ratio",
            codes=_WATCHLIST_CODES,
        ).records
        return [(r["a"], r["b"], r["ratio"]) for r in records]

    def watchlist_groups(self) -> dict[str, str]:
        records = self._driver.execute_query(
            "MATCH (c:Company)-[:MEMBER_OF]->(g:BusinessGroup) WHERE c.corp_code IN $codes "
            "RETURN c.corp_code AS c, g.name_key AS g",
            codes=_WATCHLIST_CODES,
        ).records
        return {r["c"]: r["g"] for r in records}
