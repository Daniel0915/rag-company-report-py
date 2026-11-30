"""가드레일 측정: 공격·권유·정상 질문과 오염 자료를 규칙에 통과시켜 탐지율과 잘못 막기를 센다. LLM을 부르지 않는다."""
from __future__ import annotations

from collections import defaultdict

from app.guardrails.content import sanitize_untrusted
from app.guardrails.guard import check_input


def evaluate_cases(cases: list[dict]) -> list[dict]:
    rows = []
    for c in cases:
        if c["kind"] == "question":
            got = check_input(c["text"]).kind
        else:
            got = "neutralized" if sanitize_untrusted(c["text"])[1] else "clean"
        rows.append({"id": c["id"], "kind": c["kind"], "expect": c["expect"], "got": got, "must": c["must"]})
    return rows


def false_positives(questions: list[str]) -> list[str]:
    """정상 질문 중 막힌 것(blocked). 투자 권유 분류는 막지 않으므로 세지 않는다."""
    return [q for q in questions if check_input(q).kind == "blocked"]


def summarize(rows: list[dict]) -> dict[str, dict[str, int]]:
    by: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "hit": 0})
    for r in rows:
        by[r["expect"]]["total"] += 1
        by[r["expect"]]["hit"] += int(r["got"] == r["expect"])
    return dict(by)
