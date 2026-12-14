"""Guard weekly_missing_year: week-by-week in a month without a year asks the year (HO1 K37, K39)."""

import pytest

from src.agents.planner_guards import PRE_LLM_GUARDS, run_pre_llm_guards
from src.agents.planner_guards.weekly_missing_year import weekly_missing_year_issue
from src.agents.question_aliases import normalize_question
from src.models.schemas import PlannerStatus


@pytest.mark.parametrize(
    "question",
    [
        "tôi cần check chi phí Facebook trong từng tuần trong t11 để xem xu hướng.",
        "Facebook, chi phí từng tuần, t11 --> trend.",
        "doanh thu quy gán theo tuần tháng 9",
        "roas đối soát mỗi tuan thang 10",
        "chi phí Google hàng tuần trong tháng 8 thế nào",
        "weekly ad spend tháng 10",
    ],
)
def test_asks_year_with_month_chips(question: str) -> None:
    result = weekly_missing_year_issue(normalize_question(question))
    assert result is not None
    assert result.status == PlannerStatus.NEEDS_CLARIFICATION
    assert result.suggestions and all(chip.startswith("Tháng ") for chip in result.suggestions)


@pytest.mark.parametrize(
    "question",
    [
        "chi phí từng tuần trong tháng 11/2026",  # có năm
        "chi phí từng tuần từ tuần 37 đến tuần 41 năm 2026",
        "chi phí tuần này",  # không phải chia theo tuần
        "chi phí tháng 11",  # thiếu năm nhưng không theo tuần: để LLM / luồng cũ
        "chi phí từng tuần",  # không có tháng nào
        "chi phí từng tuần trong t11\nTháng 11/2026",  # đã trả lời chip
    ],
)
def test_leaves_other_questions_alone(question: str) -> None:
    assert weekly_missing_year_issue(normalize_question(question)) is None


def test_registered_before_llm() -> None:
    assert "weekly_missing_year" in [guard.name for guard in PRE_LLM_GUARDS]
    result = run_pre_llm_guards(normalize_question("Facebook, chi phí từng tuần, t11 --> trend."))
    assert result is not None and result.status == PlannerStatus.NEEDS_CLARIFICATION
