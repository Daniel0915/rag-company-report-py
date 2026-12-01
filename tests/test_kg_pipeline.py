import json

from app.dart.errors import DartApiError

from app.kg.pipeline import run_company
from app.kg.validate import Dropped
from app.watchlist import WatchedCompany

FNF = WatchedCompany("F&F", "01568413", "383220")

_INVEST_ROW = "".join(f"<TD>{c}</TD>" for c in
    ["에프앤에프차이나", "비상장", "2005.08.03", "경영참여", "1,121", "-", "100", "4,682", "-", "-", "-", "-", "100.00", "4,682", "488,109", "26,348"])
XML = f"""<DOCUMENT><BODY>
<TITLE ATOC="Y">IX. 계열회사 등에 관한 사항</TITLE>
<TABLE><TR><TD>기업집단의 명칭</TD><TD>계열회사의 수</TD></TR><TR><TD>F&amp;F</TD><TD>21</TD></TR></TABLE>
<TITLE ATOC="Y">2. 계열회사 현황(상세)</TITLE>
<TABLE><TR><TD>상장여부</TD><TD>기업명</TD><TD>법인등록번호</TD></TR><TR><TD>상장</TD><TD>(주)에프앤에프홀딩스</TD><TD>110111-0126783</TD></TR></TABLE>
<TITLE ATOC="Y">3. 타법인출자 현황(상세)</TITLE>
<TABLE><TR><TD>법인명</TD><TD>지분율</TD></TR><TR>{_INVEST_ROW}</TR></TABLE>
</BODY></DOCUMENT>"""


class FakeDart:
    def __init__(self, xml=XML, missing=()):
        self.xml = xml
        self.missing = set(missing)
        self.fetched = []

    def fetch_document(self, rcept_no):
        self.fetched.append(rcept_no)
        if rcept_no in self.missing:
            raise DartApiError("014", "파일이 존재하지 않습니다.")
        return {f"{rcept_no}.xml": self.xml.encode()}


class FakeStore:
    def __init__(self, reports=("R1",)):
        self.reports = list(reports)
        self.writes = []

    def business_reports(self, corp_code):
        return self.reports

    def replace_company_relations(self, company, rcept_no, group, investments):
        self.writes.append((company, rcept_no, group, investments))
        return "stats"


class FakeLlm:
    def __init__(self, group=None, invest=None):
        self.group = group or {"group_name": "F&F", "as_of": "2025-12-31", "affiliates": [{"name": "(주)에프앤에프홀딩스"}]}
        self.invest = invest or {"as_of": "2025-12-31", "rows": [{"name": "에프앤에프차이나", "ratio": 100},
                                                                {"name": "없는회사", "ratio": 1}]}

    def complete_json(self, system_prompt, user_prompt):
        reply = self.invest if "타법인출자" in user_prompt and "계열회사 현황" not in user_prompt else self.group
        return reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)


def _run(dart=None, llm=None, store=None, dry_run=False):
    store = store or FakeStore()
    return run_company(FNF, dart=dart or FakeDart(), llm=llm or FakeLlm(), store=store, dry_run=dry_run, pause=0), store


def test_ok_run_writes_validated_rows():
    run, store = _run()
    assert run.status == "ok" and run.rcept_no == "R1" and store.writes[0][1] == "R1"
    assert [r.name for r in store.writes[0][3].rows] == ["에프앤에프차이나"]
    assert run.dropped == [Dropped("investment", "없는회사", "원문에 없는 이름")]
    assert run.affiliates == 1 and run.investments == 1 and run.stats == "stats"
    assert run.rows["investments"][0]["name"] == "에프앤에프차이나"


def test_failed_extraction_writes_nothing():
    run, store = _run(llm=FakeLlm(invest="not json"))
    assert run.status == "failed" and run.error and store.writes == []


def test_missing_investment_section_still_writes_group():
    xml = XML.split('<TITLE ATOC="Y">3.')[0] + "</BODY></DOCUMENT>"
    run, store = _run(dart=FakeDart(xml))
    assert run.status == "ok" and run.investments == 0 and len(store.writes) == 1


def test_no_report_skips_download():
    dart = FakeDart()
    run, _ = _run(dart=dart, store=FakeStore(reports=()))
    assert run.status == "no_report" and dart.fetched == []


def test_dry_run_does_not_write():
    run, store = _run(dry_run=True)
    assert store.writes == [] and run.status == "ok" and run.investments == 1


def test_report_without_files_falls_back_to_previous():
    # [첨부정정] 공시처럼 DART에 원문 파일이 없으면(014) 그다음 사업보고서를 쓴다
    dart = FakeDart(missing={"R2"})
    run, store = _run(dart=dart, store=FakeStore(reports=["R2", "R1"]))
    assert run.status == "ok" and run.rcept_no == "R1" and dart.fetched == ["R2", "R1"]
    assert store.writes[0][1] == "R1"


def test_other_dart_errors_fail_without_fallback():
    class Boom(FakeDart):
        def fetch_document(self, rcept_no):
            raise DartApiError("020", "요청 제한을 초과하였습니다.")

    run, store = _run(dart=Boom(), store=FakeStore(reports=["R2", "R1"]))
    assert run.status == "failed" and store.writes == []


def test_group_name_not_in_summary_is_not_written():
    llm = FakeLlm(group={"group_name": "삼성", "as_of": "2025-12-31", "affiliates": [{"name": "(주)에프앤에프홀딩스"}]})
    run, store = _run(llm=llm)
    assert store.writes[0][2].group_name is None
    assert Dropped("group", "삼성", "원문에 없는 이름") in run.dropped


def test_report_lookup_error_is_recorded_as_failure():
    class BrokenStore(FakeStore):
        def business_reports(self, corp_code):
            raise RuntimeError("neo4j down")

    run, store = _run(store=BrokenStore())
    assert run.status == "failed" and "neo4j down" in run.error and store.writes == []
