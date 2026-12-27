"""Opt-in integration: actual seed SQL -> two PostgreSQLs -> executor -> metric/reconciliation code.

Run after scripts/seed_demo_months.py with P168_SEED_INTEGRATION=1. No LLM calls.
"""

import os
from datetime import date
from decimal import Decimal

import pytest
import yaml

from scripts.report_data_coverage import run as coverage_report
from scripts.run_golden_sql import ROOT
from scripts.run_golden_sql import run as golden_report
from src.agents.query_registry import METRIC_REGISTRY, Domain
from src.models.schemas import QueryPlan
from src.services.db_connectors import ConnectorRegistry
from src.services.executor import execute_plan
from src.services.metric_report import LeftOut
from src.services.reconciliation import ReconciliationEngine
from src.services.report_builder_adapter import ReportBuilderAdapter
from src.services.trend_report import render_trend_summary, validate_trend_summary

pytestmark = pytest.mark.skipif(
    os.getenv("P168_SEED_INTEGRATION") != "1",
    reason="Requires local PostgreSQLs with issue #76 seed; set P168_SEED_INTEGRATION=1",
)
PERIODS = ["2026-08", "2026-09", "2026-10", "2026-11"]


def trend_plan(metric):
    domains = [domain for domain in Domain if domain in METRIC_REGISTRY[metric].domains]
    inputs = METRIC_REGISTRY[metric].inputs
    templates = {
        item["domain"]: item
        for item in yaml.safe_load((ROOT / "catalog/template_manifest.yaml").read_text(encoding="utf-8"))["templates"]
    }
    return QueryPlan.model_validate({
        "status": "awaiting_approval", "revision": 1, "domains": domains,
        "metrics": [name for name in METRIC_REGISTRY if name == metric or name in inputs],
        "operations": [
            {"op": "aggregate", "args": {"by": ["period", "campaign_id"]}},
            {"op": "trend_analysis", "args": {"metric": metric, "periods": PERIODS}},
        ],
        "params": {
            "grain": "month", "period_start": "2026-08-01", "period_end": "2026-12-01",
            "attribution": "linear", "currency": "VND",
        },
        "summary": "Issue #76 synthetic four-month seed",
        "queries": [
            {
                "query_id": f"q_{domain}_{period}", "domain": domain, "period": period,
                "source": "postgres", "kind": "template", "template_id": templates[domain]["template_id"],
                "template_version": templates[domain]["template_version"],
                "sql": (ROOT / templates[domain]["sql_file"]).read_text(encoding="utf-8"),
                "est_cost": {"rows_scanned": 0},
            }
            for period in PERIODS for domain in domains
        ],
    })


def bindings(plan):
    return {
        query.query_id: {
            "grain": "month", "period_start": date.fromisoformat(f"{query.period}-01"),
            "period_end": date(2026, int(query.period[-2:]) + 1, 1),
            "channels": None, "exclude_channels": None, "as_of_date": date(2026, 12, 5),
        }
        for query in plan.queries
    }


@pytest.mark.parametrize("filename", ["uc03_cases.yaml", "uc03_seed_aug_nov_cases.yaml"])
def test_actual_sql_preserves_original_goldens_and_matches_new_months(filename):
    report = golden_report(ROOT / "golden" / filename)
    assert report["passed"], report


@pytest.mark.parametrize(("metric", "totals"), [
    ("ad_spend", [550000000, 875000000, 1000000000, 1050000000]),
    ("attributed_revenue", [2150000000, 3775000000, 5000000000, 5525000000]),
    ("reconciled_revenue", [1600000000, 2670000000, 3260000000, 3280000000]),
    ("reported_roas", ["3.91", "4.31", "5.00", "5.26"]),
    ("reconciled_roas", ["2.73", "2.91", "3.11", "2.95"]),
])
def test_actual_four_month_trend_and_summary_match_independent_totals(metric, totals):
    plan = trend_plan(metric)
    with ConnectorRegistry() as connector:
        results = execute_plan(plan, bindings(plan), connector)
    assert all(result.status == "ok" for result in results)
    draft = ReportBuilderAdapter(ReconciliationEngine().reconcile).build(plan, results)
    table = draft.evidence.trend_table
    assert table.periods == PERIODS
    assert table.totals == [Decimal(value) for value in totals]
    assert draft.evidence.checks.grain == draft.evidence.checks.number == "pass"
    # email_organic sells without ads: a reconciled ROAS says so, no other metric does.
    organic = LeftOut(values=[Decimal(n) for n in (100_000_000, 120_000_000, 150_000_000, 180_000_000)], sources=["email_organic"])
    left_out = organic if metric == "reconciled_roas" else None
    assert draft.summary_text == render_trend_summary(table, add_up=True, left_out=left_out)
    assert ("(email_organic): 100.000.000 → 120.000.000 → 150.000.000 → 180.000.000 VND" in draft.summary_text) == (left_out is not None)
    assert validate_trend_summary(draft.summary_text, table, add_up=True, left_out=left_out).passed
    rows = {row.campaign_id: row for row in table.rows}
    if metric != "reconciled_revenue":
        assert "email_organic" not in rows
        assert rows["tt_awareness"].values[0] is None  # absent in August, never invented as zero
        assert rows["sept_only"].values[0] is rows["sept_only"].values[2] is rows["sept_only"].values[3] is None
    if metric in {"reported_roas", "reconciled_roas"}:
        assert rows["fb_prospect"].values[3] is None  # November zero spend, despite attributed revenue


def test_actual_november_reconciliation_zero_spend_and_median():
    data = trend_plan("reconciled_roas").model_dump()
    data["params"].update(period_start="2026-11-01", period_end="2026-12-01")
    data["queries"] = [query for query in data["queries"] if query["period"] == "2026-11"]
    data["metrics"] = list(METRIC_REGISTRY)
    data["operations"] = [
        {"op": "aggregate", "args": {"by": ["period", "campaign_id"]}},
        {"op": "flag_roas_gap", "args": {}},
    ]
    plan = QueryPlan.model_validate(data)
    with ConnectorRegistry() as connector:
        results = execute_plan(plan, bindings(plan), connector)
    evidence = ReconciliationEngine().reconcile(plan, results)
    assert evidence.checks.grain == "pass"
    rows = {row.campaign_id: row for row in evidence.rows}
    zero = rows["fb_prospect"]
    assert zero.reported_roas is zero.reconciled_roas is None
    assert not zero.flagged
    assert evidence.thresholds["2026-11"].reported_roas_median == Decimal("6")
    assert "email_organic" not in rows


def test_actual_coverage_follows_source_dates_and_does_not_double_count_attribution():
    report = coverage_report()
    marketing, sales = (report["domains"][domain] for domain in ("marketing", "sales"))
    for coverage in (marketing, sales):
        assert coverage["nonempty_months"] == PERIODS
        assert coverage["missing_months_between_bounds"] == []
    assert [row["source_row_count"] for row in marketing["months"]] == [3, 5, 4, 4]
    assert [row["source_row_count"] for row in sales["months"]] == [4, 5, 6, 5]
    assert (sales["first_date"], sales["last_date"]) == (date(2026, 8, 4), date(2026, 11, 9))
