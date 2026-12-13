import json
from dataclasses import replace
from datetime import date
from types import MappingProxyType
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from eval.run_capability_planner import run_suite
from src.agents import plan_builder
from src.agents.capability_parameters import extract_ranking, extract_threshold, trend_windows
from src.agents.capability_registry import CAPABILITY_REGISTRY
from src.agents.plan_builder import QueryValidator, build_query_plan
from src.agents.planner import PlannerAnalysis
from src.agents.query_registry import PlannerIntent
from src.services.metric_report import MetricReportInput, render_metric_summary, validate_metric_summary


async def test_independent_capability_benchmark():
    report = await run_suite()
    # "Dự báo lợi nhuận quý tiếp theo" bị forecast_issue từ chối trước LLM → classifier không chạy (16), Planner vẫn đúng.
    assert report["summary"] == {"classifier_ok": 16, "planner_ok": 17, "handoff_ok": 17}, report["cases"]


def test_pending_never_requests_sql_validation(monkeypatch):
    # Mọi intent đều đã chạy runtime → giả lập 1 capability còn integration_pending (runtime_domains rỗng),
    # để luồng proposal (capability mới sau này) vẫn được kiểm: không bind / validate SQL.
    pending = replace(CAPABILITY_REGISTRY[PlannerIntent.TREND_ANALYSIS], runtime_domains=frozenset())
    monkeypatch.setattr(
        plan_builder, "CAPABILITY_REGISTRY", MappingProxyType({**CAPABILITY_REGISTRY, PlannerIntent.TREND_ANALYSIS: pending})
    )
    validator = Mock(spec=QueryValidator)
    selector = Mock()
    analysis = PlannerAnalysis.model_validate_json(json.dumps({
        "status": "ready",
        "intent": "trend_analysis",
        "domains": ["marketing"],
        "metrics": ["ad_spend"],
        "trend_periods": [["2024-05-01", "2024-06-01"], ["2024-06-01", "2024-07-01"], ["2024-07-01", "2024-08-01"]],
        "filters": {"period_start": "2024-05-01", "period_end": "2024-08-01"},
    }))
    result = build_query_plan(analysis, validator=validator, max_rows_scanned=10, selector=selector)
    assert result.proposal.availability == "integration_pending"
    assert result.proposal.required_columns == {"marketing": ("ad_spend", "campaign_id", "period")}
    assert result.plan is None and result.bindings == {}
    assert result.error.code == "unsupported"
    assert not validator.mock_calls and not selector.mock_calls


@pytest.mark.parametrize("text", ["Top 0 chiến dịch", "Top 101 chiến dịch", "Top 3 thấp nhất", "Xếp hạng 3 chiến dịch"])
def test_ranking_requires_limit_and_consistent_direction(text):
    assert extract_ranking(text) is None


@pytest.mark.parametrize(
    ("text", "limit", "direction"),
    [
        ("3 chiến dịch có chi phí quảng cáo thấp nhất tháng 10/2026", 3, "asc"),
        ("Top 3 chiến dịch có chi phí quảng cáo cao nhất tháng 10/2026", 3, "desc"),
    ],
)
def test_ranking_accepts_bare_campaign_count_once(text, limit, direction):
    ranking = extract_ranking(text)
    assert ranking is not None
    assert (ranking.limit, ranking.direction) == (limit, direction)


@pytest.mark.parametrize("text", ["ROAS từ 200 VND", "ROAS trên 30%", "ROAS < 2 và > 1", "ROAS dưới 2024-05"])
def test_threshold_rejects_ambiguous_or_incompatible_units(text):
    assert extract_threshold(text, "reported_roas") is None


@pytest.mark.parametrize(
    ("phrase", "operator"),
    [("không dưới", "gte"), ("hơn", "gt"), ("vượt", "gt"), ("ít hơn", "lt"), ("không vượt quá", "lte")],
)
def test_threshold_maps_vietnamese_operator_phrases(phrase, operator):
    threshold = extract_threshold(f"Chi phí quảng cáo {phrase} 5 triệu tháng 10/2026", "ad_spend")
    assert threshold is not None
    assert (threshold.operator, threshold.value, threshold.unit) == (operator, 5_000_000, "VND")


def test_complete_weeks_required_for_series():
    assert len(trend_windows(date(2024, 4, 29), date(2024, 5, 20), "week", minimum=3, maximum=12)) == 3
    assert trend_windows(date(2024, 4, 30), date(2024, 5, 20), "week", minimum=3, maximum=12) == []
    assert trend_windows(date(2024, 1, 1), date(2025, 2, 1), "month", minimum=3, maximum=12) == []


def test_b_writer_requires_trusted_evidence_and_does_not_invent_numbers():
    payload = {
        "metric": "reconciled_roas", "period": "2024-05", "scope": "total", "campaign_count": 4,
        "coverage": "marketing_left_join_sales", "total_value": "2.5", "source_query_ids": ["q_mkt_1", "q_sales_1"],
    }
    evidence = MetricReportInput.model_validate(payload)
    text = render_metric_summary(evidence)
    assert "2.5 lần" in text
    assert validate_metric_summary(text, evidence).passed
    assert not validate_metric_summary(text.replace("2.5", "3.0"), evidence).passed
    with pytest.raises(ValidationError, match="provenance"):
        MetricReportInput.model_validate({**payload, "source_query_ids": ["q_mkt_1"]})
    with pytest.raises(ValidationError, match="Unexpected total value"):
        MetricReportInput.model_validate({**payload, "campaign_count": 0})
