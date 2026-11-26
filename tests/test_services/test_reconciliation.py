"""C's engine: contract boundaries and independent seed golden expectations."""

from copy import deepcopy
from pathlib import Path

import pytest
import yaml

from src.models.schemas import DomainResult
from src.services.reconciled_report_builder import ReconciledReportBuilder
from src.services.reconciliation import ReconciliationEngine
from tests.test_services.test_report_builder import _mkt, _plan, _sales

ROOT = Path(__file__).resolve().parents[2]
GOLDENS = yaml.safe_load((ROOT / "golden/uc03_cases.yaml").read_text(encoding="utf-8"))["cases"]


def results_for(plan, marketing, sales):
    records = {"marketing": marketing, "sales": sales}
    output = []
    for query in plan.queries:
        columns = (
            ["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"]
            if query.domain == "marketing" else ["period", "campaign_id", "reconciled_revenue"]
        )
        rows = []
        for record in records[query.domain]:
            if record.get("period", query.period) == query.period:
                row = {"period": query.period, "campaign_name": record["campaign_id"], "channel": "facebook", **record}
                rows.append([row[key] for key in columns])
        output.append(DomainResult(
            query_id=query.query_id, domain=query.domain, status="ok", columns=columns, rows=rows, elapsed_ms=0,
        ))
    return output


def flag_plan():
    from src.models.schemas import Operation

    plan = _plan()
    plan.operations.append(Operation(op="flag_roas_gap", args={}))
    return plan


@pytest.mark.parametrize("case", GOLDENS, ids=lambda case: case["id"])
def test_seed_golden(case):
    plan = flag_plan()
    plan.params.channels = case["params"]["channels"]
    plan.params.exclude_channels = case["params"]["exclude_channels"]
    domains = case["expected_by_domain"]
    results = results_for(plan, domains["marketing"], domains["sales"])
    evidence = ReconciliationEngine().reconcile(plan, results)
    assert evidence.checks.grain == "pass"
    assert evidence.plan_revision == plan.revision
    assert evidence.domain_results == results
    for actual, expected in zip(evidence.rows, case["expected_joined"], strict=True):
        assert {key: getattr(actual, key) for key in expected} == expected
    assert evidence.thresholds["2026-10"].reported_roas_median == case.get("expected_reported_roas_median", 5.5)
    assert [row.campaign_id for row in evidence.rows if row.flagged] == ([] if plan.params.channels else ["tt_awareness"])
    # Sales-only evidence retained with query identity; never inserted into ROAS.
    assert "email_organic" in str(evidence.domain_results)
    assert "email_organic" not in [row.campaign_id for row in evidence.rows]



def test_excluded_channel_row_rejects_reconciliation():
    # SQL đã loại kênh bị exclude; nếu vẫn lọt row của kênh đó thì coi như dữ liệu sai, không ra KPI.
    plan = flag_plan()
    plan.params.exclude_channels = ["facebook"]
    marketing = [{"campaign_id": "fb", "ad_spend": 100, "attributed_revenue": 500}]
    evidence = ReconciliationEngine().reconcile(plan, results_for(plan, marketing, []))
    assert evidence.checks.grain == "fail"
    assert evidence.rows == []


def test_strict_boundary_and_zero_spend():
    plan = flag_plan()
    rows = [
        {"campaign_id": "exact", "ad_spend": 100, "attributed_revenue": 500, "reconciled_revenue": 350},
        {"campaign_id": "below", "ad_spend": 100, "attributed_revenue": 500, "reconciled_revenue": 349},
        {"campaign_id": "zero", "ad_spend": 0, "attributed_revenue": 0, "reconciled_revenue": 100},
    ]
    evidence = ReconciliationEngine().reconcile(plan, results_for(plan, rows, rows))
    indexed = {row.campaign_id: row for row in evidence.rows}
    assert indexed["exact"].flagged is False
    assert indexed["below"].flagged is True
    assert indexed["zero"].reported_roas is indexed["zero"].reconciled_roas is None
    assert indexed["zero"].flagged is False
    assert evidence.thresholds["2026-10"].campaigns_with_spend == 2


@pytest.mark.parametrize("has_sales", [False, True])
def test_zero_spend_with_reported_revenue_never_invents_roas(has_sales):
    plan = flag_plan()
    marketing = [
        {"campaign_id": "paid", "ad_spend": 100, "attributed_revenue": 200},
        {"campaign_id": "zero", "ad_spend": 0, "attributed_revenue": 900},
    ]
    sales = [{"campaign_id": "zero", "reconciled_revenue": 450}] if has_sales else []
    evidence = ReconciliationEngine().reconcile(plan, results_for(plan, marketing, sales))
    indexed = {row.campaign_id: row for row in evidence.rows}

    assert evidence.checks.grain == "pass"
    assert indexed["zero"].attributed_revenue == 900
    assert indexed["zero"].reconciled_revenue == (450 if has_sales else 0)
    assert indexed["zero"].reported_roas is None
    assert indexed["zero"].reconciled_roas is None
    assert indexed["zero"].reported_high is False
    assert indexed["zero"].reconciled_low is False
    assert indexed["zero"].flagged is False
    assert evidence.thresholds["2026-10"].campaigns_with_spend == 1
    assert evidence.thresholds["2026-10"].reported_roas_median == 2


@pytest.mark.parametrize(
    ("domain_index", "column"),
    [
        (0, "period"), (0, "campaign_id"), (0, "campaign_name"),
        (0, "channel"), (0, "ad_spend"), (0, "attributed_revenue"),
        (1, "period"), (1, "campaign_id"), (1, "reconciled_revenue"),
    ],
)
def test_null_source_value_rejects_entire_reconciliation(domain_index, column):
    plan, results = flag_plan(), [_mkt(), _sales()]
    column_index = results[domain_index].columns.index(column)
    results[domain_index].rows[0][column_index] = None

    evidence = ReconciliationEngine().reconcile(plan, results)

    assert evidence.checks.grain == "fail"
    assert evidence.checks.number == "skipped"
    assert evidence.rows == []
    assert evidence.domain_results == results


def test_unmatched_campaigns_preserve_source_evidence_without_invented_roas():
    plan = flag_plan()
    marketing = [
        {"campaign_id": "matched", "ad_spend": 100, "attributed_revenue": 200},
        {"campaign_id": "marketing_only", "ad_spend": 50, "attributed_revenue": 100},
    ]
    sales = [
        {"campaign_id": "matched", "reconciled_revenue": 80},
        {"campaign_id": "sales_only", "reconciled_revenue": 300},
    ]
    results = results_for(plan, marketing, sales)
    evidence = ReconciliationEngine().reconcile(plan, results)
    indexed = {row.campaign_id: row for row in evidence.rows}

    assert evidence.checks.grain == "pass"
    assert set(indexed) == {"matched", "marketing_only"}
    assert indexed["marketing_only"].reconciled_revenue == 0
    assert indexed["marketing_only"].reconciled_roas == 0
    assert indexed["matched"].reconciled_roas == 0.8
    assert evidence.domain_results == results
    assert "sales_only" in str(evidence.domain_results)


@pytest.mark.parametrize("domain_index", [0, 1])
def test_duplicate_campaign_period_fails_grain_without_partial_kpis(domain_index):
    plan, results = flag_plan(), [_mkt(), _sales()]
    results[domain_index].rows.append(deepcopy(results[domain_index].rows[0]))

    evidence = ReconciliationEngine().reconcile(plan, results)

    assert evidence.checks.grain == "fail"
    assert evidence.rows == []
    assert evidence.thresholds is None


@pytest.mark.parametrize("mutation", ["duplicate", "null_key", "wrong_period", "missing_column", "nan", "negative_spend", "currency", "source_error", "duplicate_column"])
def test_rejects_bad_data_without_partial_kpis(mutation):
    plan, results = flag_plan(), [_mkt(), _sales()]
    if mutation == "duplicate":
        results[0].rows.append(deepcopy(results[0].rows[0]))
    elif mutation == "null_key":
        results[0].rows[0][1] = None
    elif mutation == "wrong_period":
        results[0].rows[0][0] = "2026-W43"
    elif mutation == "missing_column":
        results[0].columns[4] = "spend"
    elif mutation == "nan":
        results[0].rows[0][4] = float("nan")
    elif mutation == "negative_spend":
        results[0].rows[0][4] = -1
    elif mutation == "currency":
        plan.params.currency = "USD"
    elif mutation == "duplicate_column":
        results[0].columns[3] = "campaign_name"
    else:
        results[0].status, results[0].rows = "source_error", []
    evidence = ReconciliationEngine().reconcile(plan, results)
    assert evidence.checks.grain == "fail"
    assert evidence.rows == []


def test_missing_result_is_programming_error():
    with pytest.raises(ValueError, match="không khớp"):
        ReconciliationEngine().reconcile(_plan(), [_mkt()])


@pytest.mark.parametrize("zero", [False, True])
def test_no_eligible_population_has_no_invented_median(zero):
    plan = flag_plan()
    marketing = [{"campaign_id": "zero", "ad_spend": 0, "attributed_revenue": 0}] if zero else []
    evidence = ReconciliationEngine().reconcile(plan, results_for(plan, marketing, []))
    assert evidence.checks.grain == "pass"
    assert evidence.thresholds == {}


def test_compare_period_and_missing_campaign():
    plan = _plan(compare=True)
    marketing = [
        {"period": "2026-09", "campaign_id": "a", "ad_spend": 100, "attributed_revenue": 500},
        {"period": "2026-10", "campaign_id": "a", "ad_spend": 100, "attributed_revenue": 600},
        {"period": "2026-10", "campaign_id": "new", "ad_spend": 100, "attributed_revenue": 400},
    ]
    sales = [
        {"period": "2026-09", "campaign_id": "a", "reconciled_revenue": 200},
        {"period": "2026-10", "campaign_id": "a", "reconciled_revenue": 300},
    ]
    evidence = ReconciliationEngine().reconcile(plan, results_for(plan, marketing, sales))
    assert evidence.thresholds is None
    assert all(row.flagged is None for row in evidence.rows)
    assert evidence.comparisons[0].diff == 1
    assert evidence.comparisons[1].base_value is None
    assert evidence.comparisons[1].diff is None


def test_adapter_preserves_contract_and_manifest_sources():
    plan = flag_plan()
    for query in plan.queries:
        query.template_id = "mkt_spend_by_campaign" if query.domain == "marketing" else "sales_net_sales_by_campaign_linear"
    builder = ReconciledReportBuilder(lambda: "rp_c")
    draft = builder.build(plan, [_mkt(), _sales()])
    assert draft.report_id == "rp_c"
    assert draft.summary_text is None and draft.evidence.checks.number == "skipped"
    assert [source.tables for source in builder.sources(plan)] == [
        ["campaigns", "ad_spend"], ["orders", "refunds", "order_attribution"],
    ]


def test_weekly_grain_matches_plan_and_no_flags_without_operation():
    plan = _plan()
    plan.params.grain = "week"
    for query in plan.queries:
        query.period = "2026-W43"
    mkt = [{"period": "2026-W43", "campaign_id": "a", "ad_spend": 100, "attributed_revenue": 500}]
    evidence = ReconciliationEngine().reconcile(plan, results_for(plan, mkt, []))
    assert evidence.rows[0].period == "2026-W43"
    assert evidence.rows[0].reconciled_roas == 0
    assert evidence.rows[0].flagged is None
    assert evidence.thresholds is None


def test_thresholds_are_independent_per_period():
    from src.models.schemas import Operation

    plan = _plan(compare=True)
    plan.operations.append(Operation(op="flag_roas_gap", args={}))
    mkt = [
        {"period": "2026-09", "campaign_id": "a", "ad_spend": 100, "attributed_revenue": 100},
        {"period": "2026-10", "campaign_id": "a", "ad_spend": 100, "attributed_revenue": 900},
    ]
    evidence = ReconciliationEngine().reconcile(plan, results_for(plan, mkt, []))
    assert evidence.thresholds["2026-09"].reported_roas_median == 1
    assert evidence.thresholds["2026-10"].reported_roas_median == 9
