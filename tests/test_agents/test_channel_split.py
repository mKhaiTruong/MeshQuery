""" "chi phí theo từng kênh": code đọc chữ "từng kênh" → 1 số mỗi kênh; LLM không biết có lựa chọn này."""

import json
from unittest.mock import Mock

import pytest

from src.agents.channel_split import channel_split_issue, splits_by_channel, without_split_words
from src.agents.plan_builder import build_query_plan
from src.agents.planner import PlannerTicket, analyze_ticket
from src.agents.planner_models import PlannerAnalysis
from tests.test_agents.planner.support import VERIFIER_MATCH, provider

SPEND = {
    "status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"], "metric_scope": "total",
    "filters": {"grain": "month", "period_start": "2026-10-01", "period_end": "2026-11-01"}, "suggestions": [],
}


def answer(**change):
    return json.dumps({**SPEND, **change})


@pytest.mark.parametrize(("question", "split"), [
    ("chi phí theo từng kênh", True), ("chi phi theo tung kenh", True), ("mỗi kênh tiêu bao nhiêu", True),
    ("chi phí theo các kênh", True), ("ROAS theo kênh", True), ("ad spend by channel", True),
    ("chi phí từng kênh Facebook, Google", True), ("chi phí từng kênh, trừ Email", True),
    # 1 kênh ngay sau = lọc; "các / mọi kênh" = 1 số tổng; "moi kenh" không dấu có thể là "mọi kênh".
    ("chi phí theo kênh Facebook", False), ("chi phí mỗi kênh email", False), ("tổng chi phí các kênh", False),
    ("chi phí mọi kênh", False), ("chi phi moi kenh", False), ("kênh nào tốn nhất", False),
])
def test_which_words_ask_per_channel(question, split):
    assert splits_by_channel(question) is split
    assert (without_split_words(question) != question) is split


@pytest.mark.parametrize("scope", ["total", "campaign", None])
async def test_code_sets_the_scope_whatever_the_llm_says(scope):
    ticket = PlannerTicket(question="chi phí quảng cáo theo từng kênh tháng 10/2026")
    run = await analyze_ticket(ticket, llm=provider(answer(metric_scope=scope), VERIFIER_MATCH))
    assert (run.analysis.status, run.analysis.metric_scope) == ("ready", "channel")
    plan = build_query_plan(run.analysis, validator=Mock(estimate_rows=Mock(return_value=10)), max_rows_scanned=100).plan
    assert plan.operations[-1].args == {"metric": "ad_spend", "scope": "channel"}
    assert "theo kênh" in plan.summary


async def test_a_range_per_channel_is_one_sum_per_channel_not_a_trend():
    months = [["2026-08-01", "2026-09-01"], ["2026-09-01", "2026-10-01"], ["2026-10-01", "2026-11-01"]]
    trend = answer(intent="trend_analysis", metric_scope=None, trend_periods=months,
                   filters={"grain": "month", "period_start": "2026-08-01", "period_end": "2026-11-01"})
    run = await analyze_ticket(PlannerTicket(question="chi phí quảng cáo từng kênh từ tháng 8/2026 đến tháng 10/2026"), llm=provider(trend, VERIFIER_MATCH))
    assert (run.analysis.intent, run.analysis.metric_scope) == ("query_metric", "channel")
    assert [str(run.analysis.filters.period_start), str(run.analysis.filters.period_end)] == ["2026-08-01", "2026-11-01"]


@pytest.mark.parametrize("question", [
    "mỗi kênh chiếm bao nhiêu phần trăm chi phí quảng cáo tháng 10/2026", "tỉ trọng chi phí theo kênh tháng 10/2026",
    "chi phí cuối tuần theo từng kênh tháng 10/2026", "chi phí mỗi đơn theo kênh tháng 10/2026",
    "doanh thu đối soát theo từng kênh tháng 10/2026",
])
async def test_what_the_table_cannot_answer_is_refused_before_the_llm(question):
    llm = provider()  # không có câu trả lời nào: gọi là lỗi
    run = await analyze_ticket(PlannerTicket(question=question), llm=llm)
    assert (run.analysis.status, run.attempts) == ("unsupported", 0)
    assert run.analysis.unsupported_message
    llm.ainvoke.assert_not_awaited()


def test_a_threshold_or_reconciled_roas_is_not_refused():
    assert channel_split_issue("campaign nào theo từng kênh có ROAS dưới 50% trung vị") is None
    assert channel_split_issue("ROAS đối soát theo từng kênh tháng 10/2026") is None


async def test_an_amount_has_no_single_total_to_change():
    question = "chi phí quảng cáo từng kênh tháng 10/2026 trừ đi 20 triệu"
    assert (await analyze_ticket(PlannerTicket(question=question), llm=provider(SPEND, VERIFIER_MATCH))).analysis.status == "unsupported"


def test_the_llm_is_not_offered_the_channel_scope():
    scope = PlannerAnalysis.model_json_schema()["properties"]["metric_scope"]
    assert scope["anyOf"][0]["enum"] == ["total", "campaign"]
