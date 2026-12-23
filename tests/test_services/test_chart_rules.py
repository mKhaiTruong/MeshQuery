"""PR #148 sections 10–11, boundary data and fallback semantics; no LLM or database."""

import json
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.models.schemas import (
    ChartChoice,
    Comparison,
    DomainResult,
    EvidenceBundle,
    EvidenceRow,
    MetricRow,
    MetricTable,
    ReportChecks,
    TrendRow,
    TrendTable,
)
from src.services.chart_rules import allowed_charts, check_choice, default_chart


def evidence(**fields) -> EvidenceBundle:
    return EvidenceBundle(
        plan_revision=1,
        domain_results=[DomainResult(query_id="synthetic", domain="marketing", status="ok", columns=[], rows=[], elapsed_ms=0)],
        checks=ReportChecks(grain="pass", number="skipped"), **({"rows": []} | fields),
    )


CHART_FIXTURES = json.loads((Path(__file__).parents[1] / "fixtures" / "chart-rules.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", CHART_FIXTURES, ids=lambda case: case["name"])
def test_chart_rules_shared_with_frontend(case):
    charts = allowed_charts(evidence(**case["report"]))
    assert [chart.id for chart in charts if chart.kind not in {"kpi", "table"}] == case["visual_ids"]
    assert [chart.id for chart in charts if chart.kind == "kpi"] == case["kpi_ids"]
    if charts:
        assert charts[-1].id == "detail:table"
    if "selected_id" in case:
        chosen = check_choice(case["selected_id"], charts)
        assert (chosen.id if chosen else None) == (
            case["selected_id"] if case["selected_id"] in case["visual_ids"] + case["kpi_ids"] else None
        )
    if "truncated_lines" in case:
        assert check_choice("trend_by_campaign:line", charts).truncated == case["truncated_lines"]


def metric_report(n=7, metric="ad_spend", channels=4, values=None):
    values = list(range(1, n + 1)) if values is None else values
    return evidence(metric_table=MetricTable(
        metric=metric, unit="ratio" if metric.endswith("_roas") else "VND", period="2026-10",
        rows=[MetricRow(campaign_id=f"c{i}", campaign_name=f"PRIVATE_NAME_{i}",
                        channel=f"channel_{i % channels}", value=v) for i, v in enumerate(values)],
    ))


def trend_report(n=7, periods=4, metric="reconciled_roas"):
    return evidence(trend_table=TrendTable(
        metric=metric, unit="ratio" if metric.endswith("_roas") else "VND",
        periods=[f"2026-{7 + i:02d}" for i in range(periods)],
        rows=[TrendRow(campaign_id=f"c{i}", channel=f"channel_{i % 4}",
                       values=[Decimal(i + j + 1) for j in range(periods)]) for i in range(n)],
        totals=[Decimal(10 + j) for j in range(periods)],
    ))


def roas_report(n=7, period="2026-10"):
    return evidence(rows=[EvidenceRow(
        period=period, campaign_id=f"c{i}", campaign_name=f"PRIVATE_NAME_{i}", channel=f"channel_{i % 4}",
        ad_spend=100 + i, attributed_revenue=200 + i, reconciled_revenue=150 + i,
        reported_roas=i + 2, reconciled_roas=i + 1, currency="VND",
    ) for i in range(n)])


def comparison_report(n=3):
    result = roas_report(n)
    result.comparisons = [Comparison(
        campaign_id=f"c{i}", metric="reconciled_roas", base_period="2026-09", target_period="2026-10",
        base_value=i + 1, target_value=i + 2, diff=1,
    ) for i in range(n)]
    return result


SPEC_CASES = [
    ("metric_money", metric_report(), {
        "metric_by_campaign:hbar", "ad_spend_by_channel:donut", "ad_spend_by_channel:hbar", "metric_distribution:histogram",
    }),
    ("metric_roas", metric_report(metric="reconciled_roas"), {
        "metric_by_campaign:hbar", "metric_distribution:histogram",
    }),
    ("trend_four", trend_report(), {
        "trend_by_campaign:line", "trend_total:line", "trend_total:column", "trend_latest_by_campaign:hbar",
    }),
    ("trend_two", trend_report(periods=2), {
        "trend_by_campaign:column_grouped", "trend_total:column", "trend_latest_by_campaign:hbar",
    }),
    ("rows", roas_report(), {
        "roas_by_campaign:hbar_grouped", "spend_revenue_by_campaign:column_grouped", "roas_distribution:histogram",
        "ad_spend_by_channel:donut", "ad_spend_by_channel:hbar",
    }),
    ("comparison", comparison_report(), {"comparison_by_campaign:column_grouped", "comparison_diff:diverging_bar"}),
]


@pytest.mark.parametrize("name,report,expected", SPEC_CASES, ids=[c[0] for c in SPEC_CASES])
def test_spec_section_10(name, report, expected):
    charts = allowed_charts(report)
    assert {c.id for c in charts if c.kind not in ("kpi", "table")} == expected
    assert charts[-1].id == "detail:table"
    assert len({c.id for c in charts}) == len(charts)


@pytest.mark.parametrize("report,intent,expected", [
    (metric_report(), "ranking", "metric_by_campaign:hbar"),
    (metric_report(), "part_to_whole", "ad_spend_by_channel:donut"),
    (metric_report(metric="reconciled_roas"), "part_to_whole", "metric_by_campaign:hbar"),
    (trend_report(), "change_over_time", "trend_by_campaign:line"),
    (trend_report(periods=2), "change_over_time", "trend_by_campaign:column_grouped"),
    (roas_report(), "deviation", "roas_by_campaign:hbar_grouped"),
    (comparison_report(), "ranking", "comparison_diff:diverging_bar"),
    (metric_report(), "distribution", "metric_distribution:histogram"),
    (roas_report(), "correlation", "roas_by_campaign:hbar_grouped"),
    (metric_report(), "lookup", "detail:table"),
    (metric_report(), "single_value", "metric:kpi"),
    (metric_report(), None, "metric_by_campaign:hbar"),
])
def test_spec_fallback_preferences(report, intent, expected):
    assert default_chart(allowed_charts(report), intent).id == expected


@pytest.mark.parametrize("metric", ["reported_roas", "reconciled_roas", "unknown_money_metric"])
@pytest.mark.parametrize("factory", [metric_report, trend_report])
def test_non_additive_metrics_never_get_channel_totals(factory, metric):
    assert not any("_by_channel:" in c.id for c in allowed_charts(factory(metric=metric)))


@pytest.mark.parametrize("channels,donut,bars", [(1, False, False), (2, True, True), (5, True, True), (6, False, True)])
def test_donut_channel_boundaries(channels, donut, bars):
    ids = {c.id for c in allowed_charts(metric_report(n=12, channels=channels))}
    assert ("ad_spend_by_channel:donut" in ids) is donut
    assert ("ad_spend_by_channel:hbar" in ids) is bars


def test_no_channel_chart_when_every_campaign_is_its_own_channel():
    assert not any("_by_channel:" in c.id for c in allowed_charts(metric_report(n=5, channels=5)))


def test_zero_campaigns_are_removed_before_channel_grouping_and_null_channels_are_grouped():
    report = metric_report(n=5, values=[0, 0, 4, 5, 6])
    for row, channel in zip(report.metric_table.rows, ["unused1", "unused2", None, None, "google"], strict=True):
        row.channel = channel
    assert "ad_spend_by_channel:donut" in {c.id for c in allowed_charts(report)}


def test_negative_or_zero_channel_totals_forbid_donut_but_keep_bars():
    report = metric_report(values=[-10, 1, 2, 3, 0, 4, 5])
    ids = {c.id for c in allowed_charts(report)}
    assert "ad_spend_by_channel:donut" not in ids
    assert "ad_spend_by_channel:hbar" in ids


@pytest.mark.parametrize("periods", [1, 2, 3, 4])
def test_line_minimum_periods(periods):
    lines = [c for c in allowed_charts(trend_report(periods=periods)) if c.kind == "line"]
    assert bool(lines) is (periods >= 3)


def test_truncation_metadata_uses_non_null_groups_and_line_limit():
    charts = allowed_charts(trend_report(n=13))
    assert check_choice("trend_by_campaign:line", charts).truncated == 7
    assert check_choice("trend_latest_by_campaign:hbar", charts).truncated == 3
    assert check_choice("metric_by_campaign:hbar", allowed_charts(metric_report(n=13))).truncated == 3


@pytest.mark.parametrize("values,has_histogram", [
    ([1, 2, 3, 4, 5], False), ([1, 2, 3, 4, 5, 6], True),
    ([1] * 6, False), ([None, 1, 2, 3, 4, 5], False), ([0, 0, 1, 2, 3, 4], True),
])
def test_histogram_requires_six_known_values_and_multiple_bins(values, has_histogram):
    ids = {c.id for c in allowed_charts(metric_report(values=values))}
    assert ("metric_distribution:histogram" in ids) is has_histogram


def test_large_finite_values_do_not_overflow_histogram_or_allow_infinite_channel_totals():
    report = metric_report(values=[Decimal("1e308")] * 4 + [Decimal("1.2e308"), Decimal("1.4e308")], channels=2)
    charts = allowed_charts(report)
    assert check_choice("metric_by_campaign:hbar", charts) is not None
    assert not any("_by_channel:" in c.id for c in charts)
    assert check_choice("metric_distribution:histogram", charts) is not None
    opposite = metric_report(values=[Decimal("-1e308")] * 3 + [Decimal("1e308")] * 3)
    assert check_choice("metric_distribution:histogram", allowed_charts(opposite)) is None


def test_null_is_not_zero_and_empty_report_skips_all_charts():
    assert allowed_charts(evidence()) == []
    assert allowed_charts(metric_report(n=0)) == []
    assert allowed_charts(metric_report(values=[None] * 7)) == []
    zero = allowed_charts(metric_report(values=[0]))
    assert [c.id for c in zero] == ["metric:kpi", "detail:table"]
    assert default_chart([]) is None
    assert default_chart(zero).id == "metric:kpi"


def test_only_latest_period_is_used_and_report_shape_precedence_matches_frontend():
    report = roas_report(3)
    report.rows += roas_report(8, period="2026-09").rows
    assert check_choice("roas_distribution:histogram", allowed_charts(report)) is None
    report.metric_table = metric_report(n=1).metric_table
    assert [c.id for c in allowed_charts(report)] == ["metric:kpi", "detail:table"]
    report.trend_table = trend_report().trend_table
    assert check_choice("trend_by_campaign:line", allowed_charts(report)) is not None
    assert check_choice("metric:kpi", allowed_charts(report)) is None


def test_comparisons_prefer_reconciled_roas_and_ignore_null_pairs():
    report = comparison_report(n=1)
    extra = report.comparisons[0].model_copy(update={"metric": "ad_spend", "campaign_id": "other", "diff": 100})
    report.comparisons.insert(0, extra)
    assert check_choice("comparison_diff:diverging_bar", allowed_charts(report)) is None
    report.comparisons[-1].base_value = None
    report.comparisons[-1].target_value = None
    assert check_choice("comparison_by_campaign:column_grouped", allowed_charts(report)) is None


def test_choice_membership_is_specific_to_the_report_and_scatter_is_never_offered():
    charts = allowed_charts(metric_report(metric="reconciled_roas"))
    assert check_choice("ad_spend_by_channel:donut", charts) is None
    assert check_choice("reconciled_roas_by_channel:donut", charts) is None
    assert check_choice("spend_vs_revenue:scatter", allowed_charts(roas_report())) is None
    assert all(c.kind != "scatter" for _, report, _ in SPEC_CASES for c in allowed_charts(report))


@pytest.mark.parametrize("change", [
    {"id": "metric_by_campaign:hbar", "kind": "donut"}, {"kind": "scatter"},
    {"source": "rule"}, {"intent": "invented"}, {"values": [123]}, {"id": "../bad:hbar"},
])
def test_chart_choice_schema_rejects_malformed_metadata(change):
    base = {"id": "metric_by_campaign:hbar", "kind": "hbar", "intent": "ranking", "source": "llm"}
    with pytest.raises(ValidationError):
        ChartChoice.model_validate(base | change)


def test_chart_choice_is_immutable():
    choice = ChartChoice(id="detail:table", kind="table", intent="lookup", source="fallback")
    with pytest.raises(ValidationError, match="frozen"):
        choice.id = "metric:kpi"
