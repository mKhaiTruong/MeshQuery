"""Analytical contracts and raw-backed facts for all report policies."""

from decimal import Decimal
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from src.models.schemas import DomainResult, QueryPlan, QueryPlanStatus
from src.services import report_grounding_policies
from src.services.analytical_facts import AnalyticalEvidenceError, build_analytical_facts
from src.services.analytical_schema import AnalyticalClaim, FactValue, GroundedContent
from src.services.db_connectors import QueryResult
from src.services.reconciled_report_builder import ReconciledReportBuilder
from src.services.reconciliation import ReconciliationEngine
from src.services.report_builder_adapter import ReportBuilderAdapter
from tests.test_services.test_filter_report import filter_plan
from tests.test_services.test_metric_evidence import MKT_COLUMNS, SALES_COLUMNS, _cumulative_plan, make_plan
from tests.test_services.test_rank_report import rank_plan
from tests.test_services.test_trend_report import trend_plan


def _plan(case):
    plans = {
        "query_metric": lambda: make_plan("ad_spend"),
        "rank_metric": lambda: rank_plan("ad_spend", 2, "desc"),
        "filter_metric": lambda: filter_plan("ad_spend", "gte", "100", "VND"),
        "trend_analysis": lambda: trend_plan("ad_spend"),
    }
    if case in plans:
        return plans[case]()
    if case == "UC03":
        data = make_plan("reconciled_roas").model_dump(mode="json")
        data["metrics"].append("reported_roas")
        data["operations"][-1] = {"op": "flag_roas_gap", "args": {}}
        return QueryPlan.model_validate(data)
    metric = "ad_spend" if case == "compare_period" else "reconciled_roas"
    data = trend_plan(metric).model_dump(mode="json")
    data["queries"] = [query for query in data["queries"] if query["period"] != "2026-08"]
    data["params"].update(
        period_start="2026-10-01", period_end="2026-11-01",
        compare_start="2026-09-01", compare_end="2026-10-01",
    )
    data["operations"][-1] = {
        "op": "compare_period", "args": {"base": "2026-09", "target": "2026-10", "metrics": [metric]},
    }
    return QueryPlan.model_validate(data)


def _query_result(domain, sql, *, params):
    period = params["period"]
    if domain == "marketing":
        columns = MKT_COLUMNS
        values = [period, "tt_3007", "TikTok", "tiktok", 100, 650]
    else:
        columns = SALES_COLUMNS
        values = [period, "tt_3007", 260]
    return QueryResult(domain, columns, [dict(zip(columns, values, strict=True))], 1, 1)


def _report(plan, results=None):
    plan = plan.model_copy(update={"status": QueryPlanStatus.APPROVED})
    if results is None:
        results = []
        for query in plan.queries:
            payload = _query_result(query.domain, query.sql, params={"period": query.period})
            results.append(DomainResult(
                query_id=query.query_id, domain=query.domain, status="ok", elapsed_ms=1,
                columns=payload.columns, rows=[[row[col] for col in payload.columns] for row in payload.rows],
            ))
    builder = ReportBuilderAdapter(ReconciliationEngine().reconcile, fallback=ReconciledReportBuilder())
    return plan, builder.build(plan, results)


def _fact(facts, kind, *, metric=None, subject=None):
    matched = [
        f for f in facts.facts if f.kind == kind and (metric is None or f.metric == metric)
        and (subject is None or f.subject == subject)
    ]
    assert len(matched) == 1
    return matched[0]


@pytest.mark.parametrize(
    ("case", "kind", "metric", "value", "unit"),
    [
        ("query_metric", "total", "ad_spend", "100", "VND"),
        ("compare_period", "difference", "ad_spend", "0", "VND"),
        ("compare_period_two_domains", "difference", "reconciled_roas", "0", "ratio"),
        ("rank_metric", "rank", "ad_spend", "1", "position"),
        ("filter_metric", "match_count", "ad_spend", "1", "count"),
        ("trend_analysis", "total", "ad_spend", "100", "VND"),
        ("UC03", "median", "reported_roas", "6.5", "ratio"),
    ],
)
def test_shared_facts_for_each_intent(case, kind, metric, value, unit, monkeypatch):
    plan, draft = _report(_plan(case))
    before = draft.model_dump()
    forbidden = Mock(side_effect=AssertionError("Facts must not use summary rendering"))
    monkeypatch.setattr(report_grounding_policies, "validate_summary", forbidden)
    output = build_analytical_facts(plan, draft.evidence)
    fact = next(f for f in output.facts if f.kind == kind and f.metric == metric)
    assert fact.measure.value == Decimal(value) and fact.unit == unit
    assert fact.scope.intent == case.replace("_two_domains", "")
    assert len({f.fact_id for f in output.facts}) == len(output.facts)
    approved = {(q.query_id, q.domain, q.period) for q in plan.queries}
    assert all((src.query_id, src.domain, src.period) in approved for f in output.facts for src in f.provenance)
    assert draft.model_dump() == before
    forbidden.assert_not_called()


def _source(query, rows):
    return DomainResult(
        query_id=query.query_id, domain=query.domain, status="ok", columns=(
            MKT_COLUMNS if query.domain == "marketing" else SALES_COLUMNS
        ), rows=rows, elapsed_ms=1,
    )


def test_ratio_distinguishes_observed_zero_imputed_zero_and_undefined():
    plan = make_plan("reconciled_roas")
    mkt, sales = plan.queries
    plan, draft = _report(plan, [
        _source(mkt, [
            ["2026-10", "absent_sales", "A", "tiktok", 20, 0],
            ["2026-10", "zero_sales", "B", "tiktok", 10, 0],
            ["2026-10", "zero_spend", "C", "tiktok", 0, 0],
        ]),
        _source(sales, [["2026-10", "zero_sales", 0], ["2026-10", "zero_spend", 50]]),
    ])
    facts = build_analytical_facts(plan, draft.evidence)
    for subject, value, state in (
        ("absent_sales", 0, "imputed_zero"), ("zero_sales", 0, "observed"), ("zero_spend", None, "undefined"),
    ):
        fact = _fact(facts, "metric_value", subject=subject)
        assert (fact.measure.value, fact.measure.state) == (value, state)
        assert {src.role for src in fact.provenance} == {"numerator", "denominator"}
    total = _fact(facts, "total")
    assert total.measure.state == total.numerator.state == "includes_imputation"
    assert total.denominator.value == 30


def test_cumulative_reconciliation_uses_sales_anywhere_in_approved_span():
    plan = _cumulative_plan("reconciled_roas")
    rows = {
        ("marketing", "2026-08"): [["2026-08", "c1", "Campaign", "google", 100, 0]],
        ("sales", "2026-09"): [["2026-09", "c1", 300]],
    }
    plan, draft = _report(plan, [_source(q, rows.get((q.domain, q.period), [])) for q in plan.queries])
    total = _fact(build_analytical_facts(plan, draft.evidence), "total")
    assert total.periods == ("2026-08", "2026-09")
    assert total.measure == FactValue(value=Decimal("3.00"))
    assert total.numerator.value == 300


def test_trend_distinguishes_missing_rows_from_zero_spend():
    plan = trend_plan("reported_roas")
    rows = {
        "2026-08": [["2026-08", "c1", "Campaign", "google", 5, 10]],
        "2026-09": [["2026-09", "c1", "Campaign", "google", 0, 10]],
    }
    plan, draft = _report(plan, [_source(q, rows.get(q.period, [])) for q in plan.queries])
    facts = build_analytical_facts(plan, draft.evidence)
    states = {f.periods[0]: f.measure.state for f in facts.facts if f.kind == "metric_value"}
    assert states == {"2026-08": "observed", "2026-09": "undefined", "2026-10": "missing"}


def test_missing_compare_period_does_not_produce_a_difference():
    plan = _plan("compare_period")
    rows = [["2026-10", "c1", "Campaign", "google", 100, 200]]
    plan, draft = _report(plan, [_source(q, rows if q.period == "2026-10" else []) for q in plan.queries])
    facts = build_analytical_facts(plan, draft.evidence)
    assert _fact(facts, "base_value").measure.state == "missing"
    assert _fact(facts, "target_value").measure.value == 100
    assert not any(f.kind == "difference" for f in facts.facts)


def test_optional_marketing_measure_is_supported_only_when_present():
    plan = make_plan("ad_spend")
    query = plan.queries[0]
    plan, draft = _report(plan, [_source(query, [["2026-10", "c1", "Campaign", "google", 100, 200]])])
    full = build_analytical_facts(plan, draft.evidence)
    assert _fact(full, "total", metric="attributed_revenue").measure.value == 200
    result = draft.evidence.domain_results[0]
    result.columns.pop()
    result.rows[0].pop()
    reduced = build_analytical_facts(plan, draft.evidence)
    assert {f.metric for f in reduced.facts} == {"ad_spend"}


def test_ids_are_stable_across_saved_raw_result_order_and_claim_contract_round_trips():
    plan, draft = _report(_plan("compare_period_two_domains"))
    original = build_analytical_facts(plan, draft.evidence)
    draft.evidence.domain_results.reverse()
    reordered = build_analytical_facts(plan, draft.evidence)
    assert original == reordered
    base, target = (_fact(original, key) for key in ("base_value", "target_value"))
    claim = AnalyticalClaim(claim_id="cl1", fact_ids=(base.fact_id, target.fact_id), relation="eq")
    content = GroundedContent(
        policy_version="future-v1", report_id=draft.report_id, draft_revision=draft.revision,
        plan_revision=plan.revision, evidence_id=original.evidence_id, claims=(claim,), content="Ví dụ contract.",
    )
    assert GroundedContent.model_validate_json(content.model_dump_json()) == content


def test_fact_states_and_claim_reference_shape_are_strict():
    for value, state in [(None, "observed"), (1, "imputed_zero"), (0, "undefined")]:
        with pytest.raises(ValidationError):
            FactValue(value=value, state=state)
    with pytest.raises(ValidationError):
        AnalyticalClaim(claim_id="cl1", relation="gt", fact_ids=("f1", "f1"))


def test_artifact_mismatch_blocks_fact_extraction_even_if_summary_is_unchanged():
    plan, draft = _report(_plan("rank_metric"))
    draft.evidence.metric_table.rows[0].value += 1
    with pytest.raises(AnalyticalEvidenceError, match="evidence_mismatch"):
        build_analytical_facts(plan, draft.evidence)
