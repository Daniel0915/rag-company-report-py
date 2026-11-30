"""사업보고서에서 관계가 담긴 세 섹션을 고르고, 긴 표는 머리글을 반복하며 나눈다."""
from __future__ import annotations

import re
from dataclasses import dataclass

from app.vector.document import Document
from app.vector.splitter import _encoding

GROUP_SUMMARY_TITLE = "계열회사 등에 관한 사항"
AFFILIATES_TITLE = "계열회사 현황(상세)"
INVESTMENTS_TITLE = "타법인출자 현황(상세)"

_COLUMN_KEYWORD = re.compile(r"법인명|기업명")
_DIGIT = re.compile(r"\d")
_LETTER = re.compile(r"[가-힣A-Za-z]")


@dataclass(frozen=True)
class RelationSections:
    rcept_no: str
    group_summary: str | None
    affiliates: str | None
    investments: str | None


def find_relation_sections(rcept_no: str, documents: list[Document]) -> RelationSections:
    def first(title: str) -> str | None:
        return next((d.text for d in documents if title in d.metadata.get("section_title", "")), None)

    return RelationSections(rcept_no, first(GROUP_SUMMARY_TITLE), first(AFFILIATES_TITLE), first(INVESTMENTS_TITLE))


def header_line_count(text: str) -> int:
    """열 이름(법인명·기업명) 줄 뒤에서 숫자가 처음 나오는 줄의 위치. 그 앞까지가 표 머리글이다."""
    lines = text.splitlines()
    start = next((i for i, line in enumerate(lines) if _COLUMN_KEYWORD.search(line)), None)
    if start is None:
        return 0
    return next((i for i in range(start + 1, len(lines)) if _DIGIT.search(lines[i])), len(lines))


def _tokens(text: str) -> int:
    return len(_encoding().encode(text, disallowed_special=()))


def _rows(lines: list[str]) -> list[list[str]]:
    """숫자만 있는 줄(글자 없음)은 셀이 줄바꿈으로 쪼개진 것이라 앞 행에 붙인다."""
    rows: list[list[str]] = []
    for line in lines:
        if rows and line.strip() and not _LETTER.search(line):
            rows[-1].append(line)
        else:
            rows.append([line])
    return rows


def split_table(text: str, max_tokens: int = 4000, max_rows: int = 100) -> list[str]:
    """입력 토큰과 행 수(출력 JSON 크기는 행 수에 비례한다) 모두 상한 안으로 나눈다."""
    lines = text.splitlines()
    h = header_line_count(text)
    rows = _rows(lines[h:])
    if _tokens(text) <= max_tokens and len(rows) <= max_rows:
        return [text]
    header = "\n".join(lines[:h])
    budget = max_tokens - _tokens(header)
    parts: list[list[str]] = [[]]
    used = count = 0
    for row in rows:
        size = _tokens("\n".join(row)) + 1
        if parts[-1] and (used + size > budget or count == max_rows):
            parts.append([])
            used = count = 0
        parts[-1].extend(row)
        used += size
        count += 1
    return [f"{header}\n" + "\n".join(p) if header else "\n".join(p) for p in parts]
