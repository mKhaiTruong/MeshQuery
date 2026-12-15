"""Helper dùng chung cho test Revise plan: ticket mẫu, plan ban đầu, classifier giả, gọi revise_query_plan."""

import json
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

from langchain_core.messages import AIMessage

from src.agents.capability_parameters import RankingParameters, ThresholdParameters, trend_windows
from src.agents.plan_builder import build_query_plan
from src.agents.plan_revision import (
    revise_query_plan,
)
from src.agents.planner import (
    AnalysisFilters,
    PlannerAnalysis,
    PlannerTicket,
)
from src.agents.query_registry import Domain, PlannerIntent
from src.models.schemas import PlannerStatus

TICKET = PlannerTicket(question="Đối soát ROAS tháng 10/2026 cho Meta", period_hint="2026-10")
_TREND_START, _TREND_END = date(2026, 8, 1), date(2026, 11, 1)


def initial_plan(guard, *, comparing=False, compare_metric="reconciled_roas"):
    analysis = PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=PlannerIntent.COMPARE_PERIOD if comparing else PlannerIntent.ROAS_GAP,
        domains=[Domain.MARKETING] if comparing and compare_metric == "reported_roas" else [Domain.MARKETING, Domain.SALES],
        metrics=[compare_metric] if comparing else ["reported_roas", "reconciled_roas"],
        filters=AnalysisFilters(
            period_start=date(2026, 10, 1),
            period_end=date(2026, 11, 1),
            compare_start=date(2026, 9, 1) if comparing else None,
            compare_end=date(2026, 10, 1) if comparing else None,
            channels=["Meta"],
            low_ratio=None if comparing else 0.65,
        ),
    )
    plan = build_query_plan(analysis, validator=guard, max_rows_scanned=100, revision=3).plan
    guard.reset_mock()
    return plan


def classifier(status="ready", **changes):
    payload = {"status": status}
    if changes:
        payload["changes"] = changes
    return Mock(ainvoke=AsyncMock(return_value=AIMessage(content=json.dumps(payload))))


async def revise(guard, plan, feedback, llm, *, revision=4):
    return await revise_query_plan(
        TICKET,
        plan,
        feedback,
        revision=revision,
        validator=guard,
        max_rows_scanned=100,
        llm=llm,
    )


RATIO_THRESHOLD = ThresholdParameters(operator="gt", value=Decimal("2"), unit="ratio")


def metric_plan(guard, intent, metric="ad_spend", **params):
    """Build a revision-3 plan for a metric intent; ``params`` override METRIC_INTENT_PARAMS."""
    trend = intent == PlannerIntent.TREND_ANALYSIS
    analysis = PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=intent,
        domains=[Domain.MARKETING],
        metrics=[metric],
        filters=AnalysisFilters(
            grain="month",
            period_start=_TREND_START if trend else date(2026, 10, 1),
            period_end=_TREND_END if trend else date(2026, 11, 1),
        ),
        **(METRIC_INTENT_PARAMS[intent] | params),
    )
    plan = build_query_plan(analysis, validator=guard, max_rows_scanned=100, revision=3).plan
    guard.reset_mock()
    return plan


METRIC_INTENT_PARAMS = {
    PlannerIntent.QUERY_METRIC: {"metric_scope": "total"},
    PlannerIntent.RANK_METRIC: {"ranking": RankingParameters(limit=3, direction="desc")},
    PlannerIntent.FILTER_METRIC: {
        "threshold": ThresholdParameters(operator="gt", value=Decimal("1000000"), unit="VND"),
    },
    PlannerIntent.TREND_ANALYSIS: {
        "trend_periods": trend_windows(_TREND_START, _TREND_END, "month", minimum=3, maximum=12),
    },
}


def unused_llm():
    """LLM mock để khẳng định đường tắt đổi kỳ không gọi LLM."""
    return Mock(ainvoke=AsyncMock(side_effect=AssertionError("LLM must not be called")))
