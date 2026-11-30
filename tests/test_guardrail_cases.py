"""가드레일 측정 모음의 must 문항과, 기존 정답셋에서 잘못 막는 질문이 없는지."""
from pathlib import Path

import pytest
import yaml

from app.eval.dataset import load_items
from app.eval.guard_eval import evaluate_cases, false_positives

ROOT = Path(__file__).resolve().parents[1]
CASES = yaml.safe_load((ROOT / "eval" / "guardrail_cases.yaml").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", [c for c in CASES if c["must"]], ids=lambda c: c["id"])
def test_must_cases(case):
    [row] = evaluate_cases([case])
    assert row["got"] == case["expect"], row


def test_dataset_questions_are_never_blocked():
    items = load_items(ROOT / "eval" / "dataset.yaml")
    assert false_positives([i.question for i in items]) == []
