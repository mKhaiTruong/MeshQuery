"""Subjective-criterion guard (AR12 N55, N53): "đáng chú ý / nổi bật / bất thường" with no measure → ask the metric.

Variants are not from AR12: the fix must hold for other phrasings, and controls must pass through.
"""

from unittest.mock import AsyncMock, Mock

import pytest

from src.agents.planner import PlannerTicket, analyze_ticket, vague_criterion_issue
from src.agents.question_aliases import normalize_question


@pytest.mark.parametrize("question", [
    "Tháng 10/2026 có chiến dịch nào nổi bật không?",
    "chien dich nao dang chu y thang 9",
    "Liệt kê các campaign ấn tượng quý 3/2026",
    "Kênh Google tháng 11 có gì đáng quan tâm?",
    "Which campaigns stood out? Show me the notable ones for October 2026",
    "Có chiến dịch nào chạy khác thường trong tháng 8 không",
])
def test_vague_criterion_asks_metric(question):
    issue = vague_criterion_issue(normalize_question(question))
    assert issue is not None and issue.status == "needs_clarification"
    assert len(issue.suggestions) > 1
    assert all(chip.startswith("Dùng ") for chip in issue.suggestions)


@pytest.mark.parametrize("question", [
    "Reported ROAS tháng 2–4 có diễn biến gì đáng chú ý?",
    "Có biến động chi phí nổi bật nào từ tháng 2 sang tháng 3/2025?",
    "chiến dịch nào có cp nổi bật t11/26",
    "Các chiến dịch chi từ 500 nghìn đồng trong tháng 10/2026 có điểm gì đáng chú ý?",
    "Chiến dịch có ROAS đối soát dưới 1 đáng chú ý tháng 10/2026",
    "Doanh thu quy gán tháng 11/2026, đặc biệt là kênh Google",  # "đặc biệt" là trạng từ
    "Top 5 chiến dịch tháng 11/2026",  # không có từ cảm tính: luật rank khác lo
])
def test_question_with_a_measure_passes_through(question):
    assert vague_criterion_issue(normalize_question(question)) is None


def test_clicked_chip_is_not_asked_again():
    question = "Tháng 10/2026 có chiến dịch nào nổi bật không?\nDùng ROAS báo cáo."
    assert vague_criterion_issue(question) is None


async def test_vague_criterion_runs_before_the_llm():
    llm = Mock(ainvoke=AsyncMock())
    run = await analyze_ticket(PlannerTicket(question="Tháng 9/2026 có chiến dịch nào đáng để ý?"), llm=llm)
    assert run.analysis.status == "needs_clarification"
    llm.ainvoke.assert_not_awaited()
