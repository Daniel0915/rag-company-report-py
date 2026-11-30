import json

import pytest

from app.kg.extract import ExtractionError, extract_group, extract_investments
from app.kg.sections import RelationSections, split_table
from kg_samples import INVEST


class FakeLlm:
    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts: list[tuple[str, str]] = []

    def complete_json(self, system_prompt, user_prompt):
        self.prompts.append((system_prompt, user_prompt))
        return self.replies.pop(0)


def _sections(investments=INVEST, affiliates=None, summary=None):
    return RelationSections("R1", summary, affiliates, investments)


def _inv(*rows):
    return json.dumps({"as_of": "2025-12-31", "rows": list(rows)}, ensure_ascii=False)


def test_extract_investments_parses_rows_and_concatenates_batches():
    big = INVEST + "".join(f"회사{i} | 비상장 | 2020.01.01 | 일반투자 | 1 | - | 1 | 1\n" for i in range(400))
    n = len(split_table(big, 3000))
    assert n > 1
    replies = [_inv({"name": "에프앤에프차이나", "ratio": 100}), _inv({"name": "FNF HONGKONG LTD", "ratio": 100})]
    llm = FakeLlm(replies + [_inv()] * (n - 2))
    result = extract_investments(llm, _sections(big), max_tokens=3000)
    assert len(llm.prompts) == n
    assert [r.name for r in result.rows] == ["에프앤에프차이나", "FNF HONGKONG LTD"]
    assert result.rows[0].ratio == 100.0 and result.as_of == "2025-12-31"


def test_prompt_contains_section_text_and_copy_names_rule():
    llm = FakeLlm([_inv()])
    extract_investments(llm, _sections())
    system, user = llm.prompts[0]
    assert "에프앤에프차이나 | 비상장" in user
    assert "원문 표기 그대로" in system and "기말잔액" in system


def test_invalid_json_raises_extraction_error():
    with pytest.raises(ExtractionError):
        extract_investments(FakeLlm(["not json"]), _sections())


def test_wrong_shape_raises_extraction_error():
    with pytest.raises(ExtractionError):
        extract_investments(FakeLlm(['{"rows": [{"ratio": 1}]}']), _sections())


def test_missing_section_returns_empty_without_calling_llm():
    llm = FakeLlm([])
    assert extract_investments(llm, _sections(investments=None)).rows == []
    g = extract_group(llm, _sections(investments=None))
    assert g.affiliates == [] and g.group_name is None and llm.prompts == []


def test_extract_group_reads_summary_and_affiliates():
    reply = json.dumps({"group_name": "F&F", "as_of": "2025-12-31",
                        "affiliates": [{"name": "(주)에프앤에프홀딩스", "listed": True, "reg_no": "110111-0126783"}]},
                       ensure_ascii=False)
    llm = FakeLlm([reply])
    g = extract_group(llm, _sections(summary="IX. 계열회사 등에 관한 사항\nF&F | 2 | 19 | 21",
                                     affiliates="2. 계열회사 현황(상세)\n상장 | 2 | (주)에프앤에프홀딩스 | 110111-0126783"))
    assert g.group_name == "F&F" and g.affiliates[0].reg_no == "110111-0126783"
    assert "F&F | 2 | 19 | 21" in llm.prompts[0][1] and "(주)에프앤에프홀딩스" in llm.prompts[0][1]
