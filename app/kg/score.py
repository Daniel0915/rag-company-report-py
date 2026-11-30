"""추출한 워치리스트 기업 간 관계를 정답(eval/kg_gold.yaml)과 비교한다."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

import yaml

PASS_MARK = 0.95
RATIO_TOLERANCE = 0.01

Pair = tuple[str, str]


@dataclass(frozen=True)
class KgScore:
    owns_precision: float
    owns_recall: float
    ratio_match: float
    group_precision: float
    group_recall: float
    missing: list[str]
    extra: list[str]
    wrong_ratio: list[str]


def load_gold(path: str | Path) -> tuple[set[Pair], dict[Pair, float], set[frozenset[str]]]:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    ratios = {(o["owner"], o["investee"]): float(o["ratio"]) for o in data.get("owns", [])}
    group_pairs = {frozenset(p) for members in data.get("groups", []) for p in combinations(members, 2)}
    return set(ratios), ratios, group_pairs


def _ratio(hit: int, total: int) -> float:
    return hit / total if total else 0.0


def score(gold_path: str | Path, owns: list[tuple[str, str, float | None]], groups: dict[str, str]) -> KgScore:
    gold_pairs, gold_ratios, gold_groups = load_gold(gold_path)
    got = {(a, b): r for a, b, r in owns}
    hits = gold_pairs & set(got)
    wrong = [
        f"{a}->{b} {got[(a, b)]} (정답 {gold_ratios[(a, b)]})"
        for a, b in sorted(hits)
        if got[(a, b)] is None or abs(got[(a, b)] - gold_ratios[(a, b)]) > RATIO_TOLERANCE
    ]
    got_groups = {frozenset(p) for p in combinations(sorted(groups), 2) if groups[p[0]] == groups[p[1]]}
    return KgScore(
        owns_precision=_ratio(len(hits), len(got)),
        owns_recall=_ratio(len(hits), len(gold_pairs)),
        ratio_match=_ratio(len(hits) - len(wrong), len(gold_pairs)),
        group_precision=_ratio(len(got_groups & gold_groups), len(got_groups)),
        group_recall=_ratio(len(got_groups & gold_groups), len(gold_groups)),
        missing=[f"{a}->{b}" for a, b in sorted(gold_pairs - set(got))],
        extra=[f"{a}->{b}" for a, b in sorted(set(got) - gold_pairs)],
        wrong_ratio=wrong,
    )


def passes(s: KgScore) -> bool:
    return s.owns_precision >= PASS_MARK and s.group_precision >= PASS_MARK and s.ratio_match >= PASS_MARK
