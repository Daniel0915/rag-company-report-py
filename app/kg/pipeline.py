"""기업 1곳: 최신 사업보고서 받기 → 관계 섹션 추출 → 원문 대조 → 저장. 쓰기는 맨 마지막 한 번뿐이다."""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Literal

from app.dart.xml_reader import DartXmlDocumentReader
from app.kg.extract import JsonLlm, extract_group, extract_investments
from app.kg.sections import find_relation_sections
from app.kg.store import CompanyKgStore, WriteStats
from app.kg.validate import Dropped, validate_affiliates, validate_group_name, validate_investments
from app.dart.errors import DartApiError
from app.services.company_report_index import DOCUMENT_NOT_FOUND, REQUEST_INTERVAL_SECONDS
from app.watchlist import WatchedCompany

logger = logging.getLogger("app.kg")

Status = Literal["ok", "no_report", "failed"]


@dataclass
class CompanyRun:
    corp_code: str
    name: str
    status: Status
    rcept_no: str | None = None
    affiliates: int = 0
    investments: int = 0
    dropped: list[Dropped] = field(default_factory=list)
    stats: WriteStats | None = None
    error: str | None = None
    rows: dict = field(default_factory=dict)


def _fetch_first_with_files(dart, reports: list[str], pause: float) -> tuple[str, dict[str, bytes]]:
    """[첨부정정]처럼 원문 파일이 없는 공시(014)는 건너뛰고 다음 사업보고서를 받는다."""
    for i, rcept_no in enumerate(reports):
        try:
            return rcept_no, dart.fetch_document(rcept_no)
        except DartApiError as e:
            if e.status != DOCUMENT_NOT_FOUND or i == len(reports) - 1:
                raise
            logger.warning("원문 없음 %s, 이전 사업보고서로 넘어갑니다", rcept_no)
        finally:
            time.sleep(pause)
    raise AssertionError("unreachable")


def run_company(
    company: WatchedCompany,
    *,
    dart,
    llm: JsonLlm,
    store: CompanyKgStore,
    dry_run: bool,
    pause: float = REQUEST_INTERVAL_SECONDS,
) -> CompanyRun:
    run = CompanyRun(company.corp_code, company.name, "ok")
    try:
        reports = store.business_reports(company.corp_code)
        if not reports:
            run.status = "no_report"
            return run
        run.rcept_no, files = _fetch_first_with_files(dart, reports, pause)
        documents = [
            doc
            for name, data in files.items()
            if name.lower().endswith(".xml")
            for doc in DartXmlDocumentReader(data, name).read()
        ]
        sections = find_relation_sections(run.rcept_no, documents)
        group = extract_group(llm, sections)
        investments = extract_investments(llm, sections)
        affiliates, dropped_a = validate_affiliates(group.affiliates, sections.affiliates or "")
        rows, dropped_i = validate_investments(investments.rows, sections.investments or "")
        group_name, dropped_g = validate_group_name(group.group_name, sections.group_summary or "")
        group = group.model_copy(update={"group_name": group_name, "affiliates": affiliates})
        investments = investments.model_copy(update={"rows": rows})
        run.dropped = dropped_g + dropped_a + dropped_i
        run.affiliates, run.investments = len(affiliates), len(rows)
        run.rows = {
            "group_name": group.group_name,
            "as_of": investments.as_of or group.as_of,
            "affiliates": [a.model_dump() for a in affiliates],
            "investments": [r.model_dump() for r in rows],
        }
        if not dry_run:
            run.stats = store.replace_company_relations(company, run.rcept_no, group, investments)
    except Exception as e:  # noqa: BLE001 - 기업 하나의 실패가 나머지 기업을 막지 않게 기록하고 넘어간다
        logger.exception("관계 추출 실패 %s %s", company.name, run.rcept_no)
        run.status = "failed"
        run.error = f"{type(e).__name__}: {e}"
    return run
