""""t9 - t10", "t9 > t10": a range, or one month against the other? Asked with two buttons, never guessed (Khuê 2026-12-27)."""

import pytest

from src.agents.planner import PlannerTicket, analyze_ticket
from src.agents.planner_periods import range_intent
from src.agents.question_aliases import normalize_question
from src.agents.range_signs import range_sign_buttons, read_range_sign
from tests.test_agents.planner.support import provider

pytestmark = pytest.mark.real_coverage
RANGE, AGAINST = "Từ tháng 9 đến tháng 10/2026", "So sánh tháng 9 với tháng 10/2026"


def read(question):
    return read_range_sign(question, normalize_question)


@pytest.mark.parametrize("question", [
    "chi phí t9 > t10/2026", "chi phí t9 - t10/2026", "chi phí t9-t10 2026", "cp fb t9 – t10/2026", "dt t9 > t10/2026", "roas bc tháng 9 > tháng 10/2026",
    "top 3 chiến dịch chi nhiều nhất t9 > t10/2026",
])
async def test_the_sign_is_asked_about_before_any_llm_call(question):
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider())
    assert (run.analysis.status, run.analysis.suggestions) == ("needs_clarification", [RANGE, AGAINST])


@pytest.mark.parametrize(("question", "text"), [
    ("chi phí từ t8 -> t11 2026", "chi phí từ tháng 8 đến tháng 11/2026"),
    ("chi phí t9 → t10/2026", "chi phí tháng 9 đến tháng 10/2026"),
    ("chi phí t9=>t10/2026", "chi phí tháng 9 đến tháng 10/2026"),
    ("chi phí t9 --> t10/2026", "chi phí tháng 9 đến tháng 10/2026"),
    # chữ khác đã nói rõ cách đọc
    ("chi phí t9 > t10/2026 tăng bao nhiêu", "chi phí tháng 9 đến tháng 10/2026 tăng bao nhiêu"),
    ("gộp chi phí t8–t11/2026", "gộp chi phí tháng 8 đến tháng 11/2026"),
    # không phải dấu giữa 2 kỳ
    ("ROAS báo cáo > 2 t10/2026", "ROAS báo cáo > 2 tháng 10/2026"),
    ("chi phí t10/2026 > 200 triệu", "chi phí tháng 10/2026 > 200 triệu"),
])
def test_clear_wording_is_not_asked_about(question, text):
    assert read(question) == text
    assert range_sign_buttons(read(question)) == []


@pytest.mark.parametrize("sign", [">", "-"])
@pytest.mark.parametrize(("answer", "text"), [
    (RANGE, "chi phí tháng 9 đến tháng 10/2026"),
    ("cả khoảng nhé", "chi phí tháng 9 đến tháng 10/2026"),
    (AGAINST, "chi phí tháng 9 so với tháng 10/2026"),
    ("trừ nhau", "chi phí tháng 9 so với tháng 10/2026"),
])
def test_the_answer_is_written_into_the_question(sign, answer, text):
    assert read(f"chi phí t9 {sign} t10/2026\n{answer}") == text


def test_other_answers_leave_the_sign_open_and_are_kept():
    text = read("doanh thu t9 - t10/2026\nDùng doanh thu đối soát.\nTrừ Facebook")
    assert range_sign_buttons(text) == [RANGE, AGAINST] and text.endswith("\nDùng doanh thu đối soát.\nTrừ Facebook")


def test_the_range_button_lists_every_month():
    assert range_intent(PlannerTicket(question=read(f"chi phí t9 > t10/2026\n{RANGE}"))) == "trend_analysis"
    assert range_intent(PlannerTicket(question=read(f"chi phí t9 > t10/2026\n{AGAINST}"))) is None
