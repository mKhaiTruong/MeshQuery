""" "tuần trước", "3 tháng gần nhất": the first button is the period the words mean, counted from the data snapshot (2026-12-05)."""

from datetime import date

import pytest

from src.agents.planner import PlannerTicket, analyze_ticket
from src.agents.relative_periods import relative_period_buttons
from tests.test_agents.planner.support import provider

AS_OF = date(2026, 12, 5)
pytestmark = pytest.mark.real_coverage


def buttons(question, as_of=AS_OF, first=date(2026, 8, 1), end=date(2026, 12, 1)):
    return relative_period_buttons(question, as_of, lambda start, stop: first <= start and stop <= end)


@pytest.mark.parametrize(("question", "expected"), [
    ("chi phí quảng cáo tuần trước", ["Tuần 48/2026", "Tuần 47/2026", "Tuần 46/2026"]),
    ("chi phi quang cao tuan roi", ["Tuần 48/2026", "Tuần 47/2026", "Tuần 46/2026"]),
    ("last week ad spend", ["Tuần 48/2026", "Tuần 47/2026", "Tuần 46/2026"]),
    ("doanh thu đối soát tháng vừa rồi", ["Tháng 11/2026", "Tháng 10/2026", "Tháng 9/2026"]),
    ("doanh thu đối soát tháng trước nữa", ["Tháng 10/2026", "Tháng 11/2026", "Tháng 9/2026"]),
    ("xu hướng chi phí 3 tháng gần nhất", ["Tháng 9/2026 đến tháng 11/2026"]),
    ("chi phí bốn tuần qua", ["Tuần 45/2026 đến tuần 48/2026"]),
    ("ad spend last 2 months", ["Tháng 10/2026 đến tháng 11/2026"]),
    ("chi phí tháng trước\nDùng chi phí quảng cáo.", ["Tháng 11/2026", "Tháng 10/2026", "Tháng 9/2026"]),
])
def test_the_period_the_words_mean_comes_first(question, expected):
    assert buttons(question) == expected


@pytest.mark.parametrize("question", [
    "chi phí tháng 10/2026 so với tháng trước",  # kỳ đối chiếu, không phải kỳ chính
    "chi phí 2 tháng trước",                     # 1 tháng hay cả 2 tháng?
    "top 5 tuần trước",                          # số 5 là của "top"
    "chi phí 12 tháng gần nhất", "doanh thu quý trước",  # dữ liệu không đủ
    "chi phí tuần này", "mấy tháng gần đây", "doanh thu quy gán", "trước tháng 10",
])
def test_no_button_when_it_is_not_clear_or_not_in_the_data(question):
    assert buttons(question) == []


def test_year_and_quarter_edges():
    whole = {"first": date(2025, 1, 1), "end": date(2027, 2, 1)}
    assert buttons("chi phí tuần trước", date(2027, 1, 6), **whole)[0] == "Tuần 53/2026"
    assert buttons("chi phí tháng trước", date(2027, 1, 31), **whole)[0] == "Tháng 12/2026"
    assert buttons("chi phí quý trước", date(2027, 1, 1), **whole) == ["Quý 4/2026", "Quý 3/2026", "Quý 2/2026"]
    assert buttons("chi phí 2 quý gần nhất", date(2027, 1, 1), **whole) == ["Quý 3/2026 đến quý 4/2026"]


def asks(intent, metric="ad_spend"):
    return {"status": "needs_clarification", "intent": intent, "domains": ["marketing"], "metrics": [metric], "filters": {"grain": "month"},
            "suggestions": ["Vui lòng cho biết kỳ cần xem."]}


@pytest.mark.parametrize(("question", "intent", "first"), [
    ("chi phí quảng cáo tuần trước", "query_metric", "Tuần 48/2026"),
    ("kênh nào tốn nhất tuần vừa rồi", "rank_metric", "Tuần 48/2026"),
    ("xu hướng chi phí quảng cáo 3 tháng gần nhất", "trend_analysis", "Tháng 9/2026 đến tháng 11/2026"),
    # nói chuyện tiêu tiền thì không hỏi "chỉ số nào" nữa
    ("tháng trước TikTok tiêu bao nhiêu tiền quảng cáo", "query_metric", "Tháng 11/2026"),
])
async def test_every_ask_back_path_offers_it(question, intent, first):
    run = await analyze_ticket(PlannerTicket(question=question, grain="month"), llm=provider(asks(intent)))
    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions[0] == first


async def test_spending_words_with_a_period_still_ask_for_the_metric():
    """HO1 K76: the period is there, so what is missing is something else; no plan is made from "ngốn" alone."""
    run = await analyze_ticket(PlannerTicket(question="Fb hình như ngốn hơn tiktok, đưa tôi tình hình tháng 10/2026", grain="month"), llm=provider(asks("query_metric")))
    assert run.analysis.status == "needs_clarification" and run.analysis.suggestions[0] == "Dùng chi phí quảng cáo."
