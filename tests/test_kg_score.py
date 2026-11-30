import pytest

from app.kg.score import passes, score

GOLD = """
owns:
  - {owner: "A", investee: "B", ratio: 10.5}
  - {owner: "B", investee: "C", ratio: 20.0}
groups:
  - ["A", "B", "C"]
"""


@pytest.fixture
def gold(tmp_path):
    p = tmp_path / "gold.yaml"
    p.write_text(GOLD, encoding="utf-8")
    return p


ALL_SAME = {"A": "g", "B": "g", "C": "g"}


def test_perfect_extraction_scores_one(gold):
    s = score(gold, [("A", "B", 10.5), ("B", "C", 20.0)], ALL_SAME)
    assert s.owns_precision == s.owns_recall == s.ratio_match == 1.0
    assert s.group_precision == s.group_recall == 1.0 and passes(s)


def test_extra_edge_lowers_precision_and_is_listed(gold):
    s = score(gold, [("A", "B", 10.5), ("C", "A", 1.0)], ALL_SAME)
    assert s.owns_precision == 0.5 and s.owns_recall == 0.5
    assert s.extra == ["C->A"] and s.missing == ["B->C"]


def test_wrong_ratio_is_reported(gold):
    s = score(gold, [("A", "B", 1.05), ("B", "C", 20.004)], ALL_SAME)
    assert s.ratio_match == 0.5 and s.wrong_ratio == ["A->B 1.05 (정답 10.5)"] and not passes(s)


def test_group_pairs_from_membership(gold):
    s = score(gold, [("A", "B", 10.5), ("B", "C", 20.0)], {"A": "g1", "B": "g1", "C": "g2"})
    assert s.group_recall == pytest.approx(1 / 3) and s.group_precision == 1.0
