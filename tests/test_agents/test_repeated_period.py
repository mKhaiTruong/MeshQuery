"""So sánh đã ghi đủ 2 kỳ rồi nhắc lại 1 kỳ không kèm năm ("…, tuần 41 là kỳ chính"): là nhắc lại, không phải thiếu năm."""

from datetime import date

import pytest

from src.agents.planner_models import PlannerTicket
from src.agents.planner_periods import resolve_periods, ticket_periods

SEP, OCT = (date(2026, 9, 1), date(2026, 10, 1)), (date(2026, 10, 1), date(2026, 11, 1))
W39, W40, W41 = ((date.fromisocalendar(2026, week, 1), date.fromisocalendar(2026, week + 1, 1)) for week in (39, 40, 41))


@pytest.mark.parametrize(("question", "target", "base"), [
    ("So sánh doanh thu đối soát tuần 41/2026 với tuần 40/2026, tuần 41 là kỳ chính.", W41, W40),
    ("Đặt doanh thu đối soát tuần 40/2026 cạnh tuần 39/2026; tuần 40 là kỳ chính.", W40, W39),
    ("Tháng 10 là kỳ chính: so chi phí tháng 10/2026 với tháng 9/2026", OCT, SEP),
    ("So chi phí 2026-10 với 2026-09, tháng 10 là kỳ chính", OCT, SEP),
    ("So chi phí tháng 10/2026 với tháng 9/2026, tháng 9 là kỳ chính", SEP, OCT),  # nhãn thắng thứ tự thời gian
    ("So chi phí tháng 10/2026 với tháng 9/2026, tháng 10 là kỳ gốc", SEP, OCT),
    ("So chi phí tháng 10/2026 với tháng 9/2026, tháng 10 có gì lạ không", OCT, SEP),
])
def test_a_repeated_period_borrows_its_own_year(question, target, base):
    assert resolve_periods(PlannerTicket(question=question), comparing=True) == (target, base)


@pytest.mark.parametrize("question", [
    "So chi phí tháng 10/2026 với tháng 9/2026 và tháng 8",  # kỳ thứ ba
    "So chi phí tuần 41/2026 với tuần 40/2026, tuần 42 là kỳ chính",
    "So chi phí tháng 10/2025 với tháng 9/2026, tháng 10 là kỳ chính",  # có thể là 10/2026
    "So chi phí tháng 10/2026 với tháng 10/2025, tháng 10 là kỳ chính",
    "So chi phí tháng 10 với tháng 9",
    "So chi phí tuần 52/2025 với tuần 51/2025, tuần 53 là kỳ chính",  # năm 2025 không có tuần 53
    "So chi phí tháng 10/2026 với tháng 9/2026, tháng 10 là kỳ chính, tháng 9 là kỳ chính",
])
def test_anything_less_clear_is_still_asked_back(question):
    with pytest.raises(ValueError, match="ambiguous_comparison_periods|conflicting_comparison_roles"):
        resolve_periods(PlannerTicket(question=question), comparing=True)


def test_outside_a_comparison_nothing_changes():
    ticket = PlannerTicket(question="Tổng chi phí tháng 9/2026, tháng 10/2026, riêng tháng 10")
    assert ticket_periods(ticket, comparing=False)[1] == [("tháng", 10)]
