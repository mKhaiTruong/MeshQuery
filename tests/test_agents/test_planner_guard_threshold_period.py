"""Guard threshold_missing_period: money-threshold campaign filter with no period → ask the period (HO1 K59)."""

import pytest

from src.agents.planner_guards import PRE_LLM_GUARDS
from src.agents.planner_guards.threshold_missing_period import threshold_missing_period_issue
from src.agents.question_aliases import normalize_question


def _issue(text: str):
    return threshold_missing_period_issue(normalize_question(text))


@pytest.mark.parametrize("text", [
    "tôi cần các chiến dịch mà chi phí trên 5 củ.",
    "những chiến dịch nào doanh thu đối soát dưới 2 triệu",
    "campaign nào tốn hơn 10 triệu vậy",
    "chien dich co chi phi tren 3 trieu",
    "list campaigns with spend > 500k",
])
def test_threshold_filter_without_period_asks_period(text):
    issue = _issue(text)
    assert issue is not None and issue.status == "needs_clarification"
    assert issue.suggestions and all(chip.startswith("Tháng ") for chip in issue.suggestions)


@pytest.mark.parametrize("text", [
    "chiến dịch chi phí trên 5 triệu tháng 10/2026",
    "chiến dịch chi phí trên 5 triệu tháng trước",
    "chiến dịch chi phí trên 5 triệu quý 3",
    "chiến dịch nào cp trên 5tr t9",
    "chiến dịch chi phí trên 5 triệu gần đây",
    "campaigns with spend over 5 triệu last month",
    "chiến dịch chi phí trên 5 triệu năm 2026",
    "chi phí trên 5 triệu",  # không có chủ thể chiến dịch
    "chiến dịch có ROAS trên 2",  # ngưỡng không phải tiền
    "chiến dịch chi phí trên 5 triệu\nTháng 10/2026",  # đã trả lời hỏi lại
])
def test_period_or_no_money_threshold_is_left_to_llm(text):
    assert _issue(text) is None


def test_registered_before_vague_criterion():
    names = [guard.name for guard in PRE_LLM_GUARDS]
    assert names.index("money_m_unit") < names.index("threshold_missing_period") < names.index("vague_criterion")
