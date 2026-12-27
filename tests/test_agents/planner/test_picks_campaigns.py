""" "Which campaigns" is never answered with one total, whatever plan type the LLM picked."""

import pytest

from src.agents.planner import analyze_ticket
from src.agents.planner_metrics import names_both_roas, picks_campaigns
from src.agents.planner_models import PlannerTicket
from tests.test_agents.planner.support import metric_output, provider

DOMAINS = {"ad_spend": ["marketing"], "attributed_revenue": ["marketing"], "reported_roas": ["marketing"], "reconciled_roas": ["marketing", "sales"]}


async def read(question, metric, intent="query_metric", **extra):
    client = provider({**metric_output(intent, metric, DOMAINS[metric], period_start="2026-10-01", period_end="2026-11-01"), **extra}, {"verdict": "match", "metric": metric, "quote": None})
    return (await analyze_ticket(PlannerTicket(question=question), llm=client)).analysis


@pytest.mark.parametrize("question", [
    "chiến dịch nào có ROAS đối soát tốt nhất tháng 9/2026", "chien dich quang cao nao chi nhieu nhat", "which campaigns had ROAS below 2",
    "lọc chiến dịch có ROAS đối soát dưới 2", "liệt kê các campaign ROAS báo cáo trên 4", "top 5 campaign", "những chiến dịch chi hơn 200 triệu",
    "chiến dịch tệ nhất về ROAS đối soát",
])
def test_asks_for_certain_campaigns(question):
    assert picks_campaigns(question)


@pytest.mark.parametrize("question", [
    "tổng chi phí của tất cả chiến dịch tháng 10/2026", "các chiến dịch TikTok tháng 11/2026 tiêu hết bao nhiêu", "chỉ tính các chiến dịch trên Google",
    "chi phí các chiến dịch trên 3 kênh tháng 10/2026", "ROAS theo từng chiến dịch tháng 10/2026", "chi phí quảng cáo tháng 10/2026",
])
def test_one_number_for_campaigns_is_fine(question):
    assert not picks_campaigns(question)


async def test_a_threshold_turns_the_total_into_a_filter():
    analysis = await read("liệt kê các campaign ROAS báo cáo trên 4 tháng 10/2026", "reported_roas")
    assert (analysis.status, analysis.intent, analysis.metric_scope) == ("ready", "filter_metric", None)
    assert (analysis.threshold.operator, analysis.threshold.value) == ("gt", 4)


async def test_a_total_made_from_another_plan_type_is_caught_too():
    """AR12 N20: the LLM picks the two-ROAS comparison, code turns it into one ROAS total, and the filter was lost."""
    analysis = await read("lọc campaign có ROAS đối soát dưới 2 trong tháng 10/2026", "reconciled_roas", "UC03", metrics=["reported_roas", "reconciled_roas"])
    assert (analysis.status, analysis.intent, analysis.metrics) == ("ready", "filter_metric", ["reconciled_roas"])


async def test_a_direction_turns_the_total_into_a_ranking():
    analysis = await read("3 chiến dịch có doanh thu quy gán cao nhất tháng 10/2026", "attributed_revenue")
    assert (analysis.status, analysis.intent, analysis.ranking.limit) == ("ready", "rank_metric", 3)


async def test_the_gap_between_two_roas_is_asked_not_ranked_by_one():
    question = "chiến dịch nào ROAS báo cáo đẹp hơn thực tế nhiều nhất tháng 10/2026"
    assert names_both_roas(question) and not names_both_roas("chiến dịch nào ROAS báo cáo cao nhất")
    analysis = await read(question, "reported_roas")
    assert analysis.status == "needs_clarification"
    assert "Campaign nào có ROAS báo cáo cao nhưng ROAS đối soát thấp" in analysis.suggestions


async def test_all_campaigns_together_stay_one_total():
    analysis = await read("tổng chi phí quảng cáo của tất cả chiến dịch tháng 10/2026", "ad_spend")
    assert (analysis.status, analysis.intent, analysis.metric_scope) == ("ready", "query_metric", "total")
