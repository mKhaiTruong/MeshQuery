"""Code guard: an added / subtracted amount left in the question is refused (AR12 N86); N83 is read by manager_amount.py."""

from unittest.mock import AsyncMock, Mock

import pytest

from src.agents.planner import PlannerTicket, analyze_ticket, arithmetic_adjustment_issue
from src.agents.question_aliases import normalize_question


@pytest.mark.parametrize("question", [
    "Tính chi phí quảng cáo tháng 10/2026 trừ đi 20 triệu ngân sách dự phòng.",
    "So sánh cp qc t8 và t9/2026, trừ 10tr của Facebook khỏi kết quả tháng 9.",
    "chi phi ads t10/2026 tru di 5 trieu",
    "doanh thu tháng 9/2026 cộng thêm 10% thuế",
    "chi phí quảng cáo tháng 11/2026 bớt 2,5 tỷ",
])
def test_amount_adjustment_is_refused(question):
    issue = arithmetic_adjustment_issue(normalize_question(question))
    assert issue is not None and issue.status == "unsupported"


@pytest.mark.parametrize("question", [
    "cp ads t10 so voi t11/26, tru kenh gg",
    "roas thuc te t11/2026 tru Email",
    "chi phi ads quy 3/2026, ko tinh email va tru fb",
    "Tìm các campaign trên Google có cp qc > 15tr ở tháng 8/2026.",
    "Liệt kê các chiến dịch có chi phí quảng cáo trên 20 triệu trong tháng 10/2026",
    "Top 5 chiến dịch tháng 11/2026 trừ 2 chiến dịch Email",
])
def test_channel_exclusion_and_thresholds_pass_through(question):
    assert arithmetic_adjustment_issue(normalize_question(question)) is None


async def test_guard_runs_before_the_llm():
    llm = Mock(ainvoke=AsyncMock())
    run = await analyze_ticket(PlannerTicket(question="Chi phí quảng cáo tháng 10/2026 cộng thêm 10% thuế."), llm=llm)
    assert run.analysis.status == "unsupported"
    llm.ainvoke.assert_not_awaited()
