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
from app.kg.validate import Dropped, validate_affiliates, validate_investments
from app.services.company_report_index import REQUEST_INTERVAL_SECONDS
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
    run.rcept_no = store.latest_business_report(company.corp_code)
    if run.rcept_no is None:
        run.status = "no_report"
        return run
    try:
        files = dart.fetch_document(run.rcept_no)
        time.sleep(pause)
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
        group = group.model_copy(update={"affiliates": affiliates})
        investments = investments.model_copy(update={"rows": rows})
        run.dropped = dropped_a + dropped_i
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
