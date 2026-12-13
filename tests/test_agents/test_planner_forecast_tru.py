"""Forecast guard (AR12 N72) and plain ASCII "tru <channel>" spelled as an exclusion for the LLM (AR12 N82).

Variants are not from AR12: each fix must hold for other phrasings, and controls must pass through.
"""

import json
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents.planner import PlannerTicket, _llm_question, analyze_ticket, forecast_issue
from src.agents.question_aliases import normalize_question


@pytest.mark.parametrize("question", [
    "fb t12 cp bao nhieu, du doan ca thang nhe",
    "Dự báo ROAS đối soát tháng 1/2027",
    "du bao doanh thu quy gan Google thang sau",
    "forecast ad spend for December 2026",
    "predict ROAS next month",
])
def test_forecast_is_refused(question):
    issue = forecast_issue(normalize_question(question))
    assert issue is not None and issue.status == "unsupported"


@pytest.mark.parametrize("question", [
    "chi phí quảng cáo tháng 12/2026",
    "So sánh ROAS báo cáo tháng 10 và tháng 11/2026",
    "doanh thu dự kiến",  # không phải "dự báo / dự đoán": để LLM / luật khác xử lý
    "xu hướng chi phí quảng cáo từ tháng 8 đến tháng 11/2026",
])
def test_non_forecast_passes_through(question):
    assert forecast_issue(normalize_question(question)) is None


async def test_forecast_guard_runs_before_the_llm():
    llm = Mock(ainvoke=AsyncMock())
    run = await analyze_ticket(PlannerTicket(question="du doan chi phi ads thang 1/2027"), llm=llm)
    assert run.analysis.status == "unsupported"
    llm.ainvoke.assert_not_awaited()


@pytest.mark.parametrize(("question", "llm_text"), [
    ("roas thuc te t11/2026 tru Email", "ROAS đối soát tháng 11/2026 không tính Email"),
    ("cp ads t10/26 tru fb va tiktok ra", "chi phí quảng cáo tháng 10/2026 không tính Facebook và TikTok"),
    ("doanh thu quy gan t9/26, tru gg, fb", "doanh thu quy gán tháng 9/2026, không tính Google và Facebook"),
])
def test_ascii_tru_is_spelled_as_exclusion_for_the_llm(question, llm_text):
    assert _llm_question(normalize_question(question)) == llm_text


@pytest.mark.parametrize("question", [
    "du tru chi phi Google t10/26",  # "dự trù", không phải "trừ"
    "chi phi qc t10/2026 trừ Email",  # có dấu: không đổi
    "chi phi qc t10/2026",
])
def test_llm_text_unchanged_without_ascii_tru_channel(question):
    assert _llm_question(normalize_question(question)) == normalize_question(question)


async def test_ascii_tru_still_asks_back_but_proposes_the_exclusion():
    """J32 rule kept: plain "tru" never goes ready; the LLM's exclude reading becomes the proposal."""
    answer = {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
              "filters": {"grain": "month", "period_start": "2026-10-01", "period_end": "2026-11-01",
                          "exclude_channels": ["email"]}, "metric_scope": "total"}
    verdict = {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"}
    llm = Mock(ainvoke=AsyncMock(side_effect=[AIMessage(content=json.dumps(answer)),
                                              AIMessage(content=json.dumps(verdict))]))
    run = await analyze_ticket(PlannerTicket(question="chi phi qc t10/2026 tru Email"), llm=llm)
    assert run.analysis.status == "needs_clarification"
    assert "không tính Email" in llm.ainvoke.await_args_list[0].args[0][1].content
    proposed = run.analysis.proposed
    assert proposed is not None and proposed.filters.exclude_channels == ["email"]
    assert not proposed.filters.channels
