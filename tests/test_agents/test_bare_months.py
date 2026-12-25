"""Kỳ viết "10/2026" không có chữ "tháng" (issue #1): đọc giống hệt bản viết đủ chữ, hoặc giữ nguyên để app hỏi lại."""

from datetime import date
from unittest.mock import AsyncMock, Mock

import pytest

from src.agents.bare_months import spell_bare_months
from src.agents.planner import PlannerTicket, _expand_short_years
from src.agents.planner_periods import ticket_periods
from src.agents.question_aliases import normalize_question
from src.models.schemas import PlannerStatus
from tests.test_agents.plan_revision.support import initial_plan, revise


def read(question):
    text = _expand_short_years(normalize_question(question))
    windows, partial, *_ = ticket_periods(PlannerTicket(question=text), False)
    return [(start.isoformat()[:7], end.isoformat()[:7]) for start, end in windows], partial


@pytest.mark.parametrize(("bare", "spelled"), [
    ("chi phí quảng cáo 10/2026", "chi phí quảng cáo tháng 10/2026"),
    ("chi phi ads 9/2026 k tinh gg", "chi phi ads thang 9/2026 k tinh gg"),
    ("CHI PHÍ 01 / 2027", "CHI PHÍ THÁNG 1/2027"),
    ("so sánh chi phí 9/2026 và 10/2026", "so sánh chi phí tháng 9/2026 và tháng 10/2026"),
    ("chi phí tháng 9/2026 vs 10/2026", "chi phí tháng 9/2026 vs tháng 10/2026"),
    ("chi phí tháng 9 với 10/2026", "chi phí tháng 9 với tháng 10/2026"),
    ("chi phí tháng 8, 9 và 10/2026", "chi phí tháng 8, tháng 9 và tháng 10/2026"),
    ("chi phí từ t8 đến 10/2026", "chi phí từ tháng 8 đến tháng 10/2026"),
    ("chi phí tháng 8-10/2026", "chi phí tháng 8 đến tháng 10/2026"),
    ("chi phí 8/2026-10/2026", "chi phí tháng 8/2026 và tháng 10/2026"),  # trước đây đọc thành mỗi "2026-10"
    ("doanh thu đối soát từ giữa tháng 9 tới hết 10/2026", "doanh thu đối soát từ giữa tháng 9 tới hết tháng 10/2026"),
    ("ROAS đối soát dưới 0.8, 10/2026", "ROAS đối soát dưới 0.8, tháng 10/2026"),
    ("top 5 chiến dịch chi phí cao nhất\n10/2026", "top 5 chiến dịch chi phí cao nhất\ntháng 10/2026"),
    ("chi phí quảng cáo tháng 10 top 5\n10/2026", "chi phí quảng cáo tháng 10 top 5\ntháng 10/2026"),  # số cuối dòng trên không dính xuống
    ("chi qcao thro từng keng6 10/2026", "chi qcao thro từng keng6 tháng 10/2026"),
])
def test_reads_like_the_spelled_out_month(bare, spelled):
    assert read(bare) == read(spelled)
    assert read(bare)[0]


@pytest.mark.parametrize("question", [
    # Thiếu chữ "tháng" ở cả 2 đầu: chèn vào 1 đầu là mất đầu kia.
    "chi phí từ 8 đến 10/2026", "chi phí 8-10/2026", "chi phí 8, 9 và 10/2026", "chi phí 9 vs 10/2026", "chi phí từ 8/2026 đến 10",
    # Có thể là tuần / quý.
    "chi phí tuần 9/2026 so với 10/2026", "chi phí theo tuần 10/2026", "chi phi quy 2/2026 va 3/2026", "chi phí Q3/2026 và 10/2026",
    # Không phải tháng, hoặc đã đọc được.
    "chi phí 13/2026", "chi phí 9/2026 và 13/2026", "tỉ lệ 1/2000", "chi phí ngày 5 10/2026", "chi phí ngày 5/2026",
    "chi phí 31/10/2026", "từ 01/08/2026 đến 31/10/2026", "chi phí 10/26", "sale 12/12", "chi phí 2026-10",
    "chi phí tháng 10/2026", "chi phi thang 10/2026", "chi phí t10/2026", "thangs 9/2026",
])
def test_keeps_what_is_not_surely_a_month(question):
    assert spell_bare_months(question) == question


def test_never_drops_one_end_of_a_range():
    for question in ("chi phí từ 8 đến 10/2026", "chi phí 9 và 10/2026", "chi phí 8/2026 -10"):
        assert read(question) == ([], [])  # không đọc ra kỳ nào → hỏi lại, thay vì trả lời mỗi 1 tháng


async def test_analyst_change_request_reads_it_too():
    guard, llm = Mock(estimate_rows=Mock(return_value=10)), Mock(ainvoke=AsyncMock())
    built = await revise(guard, initial_plan(guard), "Đổi sang 11/2026", llm)
    assert built.status == PlannerStatus.READY and built.plan.params.period_start == date(2026, 11, 1)
    llm.ainvoke.assert_not_awaited()  # chỉ đổi kỳ: code làm, không tốn lượt LLM
