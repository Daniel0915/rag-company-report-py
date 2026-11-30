from app.kg.sections import find_relation_sections, header_line_count, split_table
from app.vector.document import Document

INVEST = (
    "3. 타법인출자 현황(상세)\n\n☞ 본문 위치로 이동\n"
    "(기준일 : | 2025년 12월 31일 | ) | (단위 : 백만원, 주, %)\n"
    "법인명 | 상장여부 | 최초취득일자 | 출자목적 | 최초취득금액 | 기초잔액 | 증가(감소) | 기말잔액 | 최근사업연도재무현황\n"
    "수량 | 지분율 | 장부가액 | 취득(처분) | 평가손익 | 수량 | 지분율 | 장부가액 | 총자산 | 당기순손익\n"
    "수량 | 금액\n"
    "에프앤에프차이나 | 비상장 | 2005.08.03 | 경영참여 | 1,121 | - | 100 | 4,682 | - | - | - | - | 100.00 | 4,682 | 488,109 | 26,348\n"
    "FNF HONGKONG LTD | 비상장 | 2017.09.22 | 경영참여 | 2,888 | 20,000,000 | 100 | 2,888 | - | - | - | 20,000,000 | 100.00 | 2,888 | 71,828 | 1,042\n"
)


def test_header_ends_before_first_data_row():
    assert header_line_count(INVEST) == 7  # 마지막 머리글 줄은 "수량 | 금액"


def test_header_count_is_zero_without_column_keyword():
    assert header_line_count("그냥 본문\n숫자 1 | 2\n") == 0


def test_split_repeats_header_and_keeps_every_row():
    big = INVEST + "".join(
        f"회사{i} | 비상장 | 2020.01.01 | 일반투자 | 1 | - | 1 | 1 | - | - | - | - | 1.00 | 1 | 1 | 1\n" for i in range(400)
    )
    parts = split_table(big, max_tokens=1500)
    assert len(parts) > 1
    head = "\n".join(INVEST.splitlines()[:7])
    assert all(p.startswith(head) for p in parts)
    rows = [line for p in parts for line in p.splitlines()[7:]]
    assert sum(line.startswith("회사") for line in rows) == 400


def test_split_keeps_continuation_line_with_its_row():
    row = "삼성전자 | 상장 | - | 경영참여 | 544,418 | 508,157 | 8.\n51 | 27,033,960\n"
    big = INVEST + row * 300
    for part in split_table(big, max_tokens=1500):
        body = part.splitlines()[7:]
        assert not body or not body[0].startswith("51 |")


def test_short_section_is_not_split():
    assert split_table(INVEST) == [INVEST]


def test_find_relation_sections_picks_three_titles():
    docs = [
        Document(text=t, metadata={"section_title": t.split("\n")[0]})
        for t in ["IX. 계열회사 등에 관한 사항\n요약", "2. 계열회사 현황(상세)\n표", INVEST, "1. 회사의 개요\n본문"]
    ]
    s = find_relation_sections("20260310000001", docs)
    assert s.rcept_no == "20260310000001"
    assert s.group_summary.startswith("IX.") and s.affiliates.startswith("2.") and s.investments.startswith("3.")


def test_missing_section_is_none():
    docs = [Document(text="2. 계열회사 현황(상세)\n표", metadata={"section_title": "2. 계열회사 현황(상세)"})]
    s = find_relation_sections("r", docs)
    assert s.investments is None and s.group_summary is None
