from decimal import Decimal

import pytest

from src.agents.query_registry import METRIC_REGISTRY, Domain
from src.models.schemas import DomainResult, QueryPlan
from src.services.metric_evidence import MetricEvidenceError, build_metric_evidence
from src.services.metric_report import render_metric_summary, validate_metric_summary

MKT_COLUMNS = ["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"]
SALES_COLUMNS = ["period", "campaign_id", "reconciled_revenue"]


def make_plan(metric, scope="total", *, op="query_metric", arg_metric=None):
    domains = [domain for domain in Domain if domain in METRIC_REGISTRY[metric].domains]
    inputs = METRIC_REGISTRY[metric].inputs
    plan_metrics = [name for name in METRIC_REGISTRY if name == metric or name in inputs]
    return QueryPlan.model_validate({
        "status": "awaiting_approval",
        "revision": 1,
        "domains": domains,
        "metrics": plan_metrics,
        "operations": [
            {"op": "aggregate", "args": {"by": ["period", "campaign_id"]}},
            {"op": op, "args": {"metric": arg_metric or metric, "scope": scope}},
        ],
        "params": {"period_start": "2026-10-01", "period_end": "2026-11-01", "attribution": "linear", "currency": "VND"},
        "summary": f"Truy vấn {metric} theo chiến dịch, kỳ 2026-10.",
        "queries": [
            {
                "query_id": "q_mkt_1" if domain == Domain.MARKETING else "q_sales_1",
                "domain": domain,
                "period": "2026-10",
                "source": "postgres",
                "template_id": (
                    "mkt_spend_by_campaign" if domain == Domain.MARKETING else "sales_net_sales_by_campaign_linear"
                ),
                "template_version": 1,
                "kind": "template",
                "sql": "SELECT 1",
                "est_cost": {"rows_scanned": 0},
            }
            for domain in domains
        ],
    })


def marketing_result(rows, status="ok"):
    return DomainResult(
        query_id="q_mkt_1", domain=Domain.MARKETING, status=status, columns=MKT_COLUMNS, rows=rows, elapsed_ms=5
    )


def sales_result(rows):
    return DomainResult(
        query_id="q_sales_1", domain=Domain.SALES, status="ok", columns=SALES_COLUMNS, rows=rows, elapsed_ms=5
    )


MKT_ROWS = [
    ["2026-10", "fb_1024", "FB Q4 Retarget", "facebook", "100.10", 450],
    ["2026-10", "gg_2031", "GG Search", "google", 200, "620.5"],
]
SALES_ROWS = [["2026-10", "fb_1024", "400.25"], ["2026-10", "tt_3007", 100]]


@pytest.mark.parametrize(
    ("metric", "result", "coverage", "total", "query_id"),
    [
        ("ad_spend", marketing_result(MKT_ROWS), "marketing_campaigns", Decimal("300.10"), "q_mkt_1"),
        ("attributed_revenue", marketing_result(MKT_ROWS), "marketing_campaigns", Decimal("1070.5"), "q_mkt_1"),
        ("reconciled_revenue", sales_result(SALES_ROWS), "sales_attributed_campaigns", Decimal("500.25"), "q_sales_1"),
    ],
)
def test_total_scope_sums_column_with_decimal(metric, result, coverage, total, query_id):
    evidence = build_metric_evidence(make_plan(metric), [result])
    assert evidence.metric == metric and evidence.scope == "total" and evidence.period == "2026-10"
    assert evidence.coverage == coverage
    assert evidence.campaign_count == 2
    assert evidence.total_value == total and isinstance(evidence.total_value, Decimal)
    assert evidence.source_query_ids == (query_id,)


def test_campaign_scope_has_no_total():
    evidence = build_metric_evidence(make_plan("ad_spend", "campaign"), [marketing_result(MKT_ROWS)])
    assert evidence.scope == "campaign"
    assert evidence.campaign_count == 2
    assert evidence.total_value is None


@pytest.mark.parametrize("scope", ["total", "campaign"])
def test_empty_period_has_zero_campaigns_and_no_total(scope):
    evidence = build_metric_evidence(make_plan("ad_spend", scope), [marketing_result([])])
    assert evidence.campaign_count == 0
    assert evidence.total_value is None
    text = render_metric_summary(evidence)
    assert "Không có dữ liệu" in text
    assert validate_metric_summary(text, evidence).passed


def test_rendered_summary_validates_against_evidence():
    evidence = build_metric_evidence(make_plan("ad_spend"), [marketing_result(MKT_ROWS)])
    text = render_metric_summary(evidence)
    assert "300.10 VND" in text
    assert validate_metric_summary(text, evidence).passed


def test_reported_roas_is_total_attributed_over_total_spend():
    evidence = build_metric_evidence(make_plan("reported_roas"), [marketing_result(MKT_ROWS)])
    assert evidence.coverage == "marketing_campaigns"
    assert evidence.source_query_ids == ("q_mkt_1",)
    assert evidence.campaign_count == 2
    assert evidence.total_value == Decimal("3.57")  # 1070.5 / 300.10 = 3.5671...


def test_reconciled_roas_left_joins_sales_onto_marketing_campaigns():
    results = [marketing_result(MKT_ROWS), sales_result(SALES_ROWS)]
    evidence = build_metric_evidence(make_plan("reconciled_roas"), results)
    assert evidence.coverage == "marketing_left_join_sales"
    assert evidence.source_query_ids == ("q_mkt_1", "q_sales_1")
    assert evidence.campaign_count == 2
    # tt_3007 has Sales revenue but no Marketing row, so it is left out: 400.25 / 300.10 = 1.3337...
    assert evidence.total_value == Decimal("1.33")
    text = render_metric_summary(evidence)
    assert "1.33 lần" in text
    assert validate_metric_summary(text, evidence).passed


def test_roas_rounds_half_up_to_two_places():
    rows = [["2026-10", "fb_1", "x", "fb", 8, 1]]
    assert build_metric_evidence(make_plan("reported_roas"), [marketing_result(rows)]).total_value == Decimal("0.13")


@pytest.mark.parametrize(
    ("metric", "results"),
    [
        ("reported_roas", [marketing_result([["2026-10", "fb_1", "x", "fb", "0", 450]])]),
        ("reconciled_roas", [marketing_result([["2026-10", "fb_1", "x", "fb", 0, 0]]), sales_result([["2026-10", "fb_1", 9]])]),
    ],
)
def test_roas_with_zero_spend_has_no_total(metric, results):
    evidence = build_metric_evidence(make_plan(metric), results)
    assert evidence.campaign_count == 1
    assert evidence.total_value is None
    text = render_metric_summary(evidence)
    assert "Không xác định được giá trị tổng hợp" in text
    assert validate_metric_summary(text, evidence).passed


@pytest.mark.parametrize("metric", ["reported_roas", "reconciled_roas"])
def test_roas_campaign_scope_has_no_total(metric):
    results = [marketing_result(MKT_ROWS), sales_result(SALES_ROWS)][: len(METRIC_REGISTRY[metric].domains)]
    evidence = build_metric_evidence(make_plan(metric, "campaign"), results)
    assert evidence.campaign_count == 2 and evidence.total_value is None


def test_source_error_raises():
    with pytest.raises(MetricEvidenceError, match="source_error"):
        build_metric_evidence(make_plan("ad_spend"), [marketing_result([], status="source_error")])


@pytest.mark.parametrize(
    ("plan", "results", "message"),
    [
        (make_plan("ad_spend", arg_metric="invented_metric"), [marketing_result(MKT_ROWS)], "unsupported_metric"),
        (make_plan("reconciled_roas"), [marketing_result(MKT_ROWS)], "domain_results_mismatch"),
        (make_plan("ad_spend", op="rank_metric"), [marketing_result(MKT_ROWS)], "query_metric_operation_required"),
        (make_plan("ad_spend"), [], "domain_results_mismatch"),
        (make_plan("ad_spend"), [sales_result(SALES_ROWS)], "domain_results_mismatch"),
        (make_plan("ad_spend"), [marketing_result([["2026-10", "fb_1", "x", "fb", None, 1]])], "invalid_numeric_result"),
        (make_plan("ad_spend"), [marketing_result([["2026-10", " ", "x", "fb", 1, 1]])], "invalid_campaign_id"),
    ],
)
def test_invalid_inputs_raise(plan, results, message):
    with pytest.raises(MetricEvidenceError, match=message):
        build_metric_evidence(plan, results)


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        # A September row inside an October plan must not be reported as October.
        ([["2026-09", "fb_1", "x", "fb", 100, 200]], "period_mismatch"),
        # Spend 100 repeated for the same (period, campaign_id) would sum to 200.
        ([["2026-10", "fb_1", "x", "fb", 100, 200], ["2026-10", "fb_1", "x", "fb", 100, 200]], "duplicate_row"),
        # Spend -100 with revenue 200 would give ROAS -2.00.
        ([["2026-10", "fb_1", "x", "fb", -100, 200]], "negative_spend"),
    ],
    ids=["september_row", "repeated_spend_100", "spend_minus_100"],
)
def test_rows_rejected_like_reconciliation_engine(rows, message):
    with pytest.raises(MetricEvidenceError, match=message):
        build_metric_evidence(make_plan("reported_roas"), [marketing_result(rows)])
