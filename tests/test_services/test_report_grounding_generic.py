from datetime import date
from unittest.mock import Mock

import pytest

from src.agents.query_registry import Domain
from src.models.schemas import DomainResult, QueryPlan
from src.services import report_grounding_uc03
from src.services.report_builder import RawReportBuilder
from src.services.report_grounding import validate_final_report_grounding, validate_report_grounding


@pytest.fixture
def raw_report():
    # Preserve coverage for a saved legacy report. New single-domain comparisons are proposals.
    plan = QueryPlan.model_validate({
        "status": "approved", "revision": 4, "domains": ["sales"], "metrics": ["reconciled_revenue"],
        "summary": "So sánh hai kỳ",
        "operations": [{"op": "compare_period", "args": {
            "base": "2026-09", "target": "2026-10", "metrics": ["reconciled_revenue"],
        }}],
        "params": {
            "grain": "month", "period_start": date(2026, 10, 1), "period_end": date(2026, 11, 1),
            "compare_start": date(2026, 9, 1), "compare_end": date(2026, 10, 1),
            "attribution": "linear", "currency": "VND",
        },
        "queries": [{
            "query_id": f"q_sales_{index}", "period": period, "domain": "sales", "source": "postgres",
            "template_id": "sales_net_sales_by_campaign_linear", "template_version": 1, "kind": "template",
            "sql": "SELECT 1", "est_cost": {"rows_scanned": 1},
        } for index, period in enumerate(("2026-10", "2026-09"), 1)],
    })
    results = [
        DomainResult(
            query_id=query.query_id,
            domain=query.domain,
            status="ok",
            columns=["period", "campaign_id", "reconciled_revenue"],
            rows=[[query.period, "sale_campaign", 250.0]],
            elapsed_ms=1,
        )
        for query in plan.queries
    ]
    return plan, RawReportBuilder().build(plan, results)


_COMPACT_SUMMARY = "Đã chạy 2 truy vấn kỳ 2026-09, 2026-10 theo kế hoạch revision 4: Sales 2 dòng."


def test_single_domain_raw_report_does_not_use_uc03_policy(raw_report, monkeypatch):
    plan, draft = raw_report
    blocked = Mock(side_effect=AssertionError("UC03 policy must not be invoked"))
    monkeypatch.setattr(report_grounding_uc03, "validate_uc03_summary", blocked)
    assert validate_report_grounding(draft, draft.evidence.model_copy(deep=True), plan=plan).passed
    assert validate_final_report_grounding(draft.summary_text, draft, plan=plan).passed
    draft.summary_text = _COMPACT_SUMMARY
    assert validate_report_grounding(draft, draft.evidence.model_copy(deep=True), plan=plan).passed
    blocked.assert_not_called()


@pytest.mark.parametrize(
    ("change", "code"),
    [
        ("draft_snapshot", "evidence_mismatch"),
        ("plan_revision", "invalid_evidence"),
        ("query_id", "invalid_provenance"),
        ("domain", "invalid_provenance"),
        ("period", "invalid_evidence"),
        ("row_count", "unsupported_claim"),
    ],
)
def test_common_checks_for_non_uc03_report(raw_report, change, code):
    plan, draft = raw_report
    draft.summary_text = _COMPACT_SUMMARY
    trusted = draft.evidence.model_copy(deep=True)
    if change == "draft_snapshot":
        draft.evidence.domain_results[0].rows[0][2] = 270.0
    elif change == "plan_revision":
        plan.revision += 1
    elif change == "query_id":
        plan.queries[0].query_id = "unknown"
    elif change == "domain":
        plan.queries[0].domain = Domain.MARKETING
    elif change == "period":
        plan.queries[0].period = "2026-08"
    else:
        draft.summary_text = draft.summary_text.replace("Sales 2 dòng", "Sales 3 dòng")
    assert validate_report_grounding(draft, trusted, plan=plan).code == code


def test_final_grounding_raw_compare_accepts_only_supported_claims(raw_report):
    plan, draft = raw_report
    assert validate_final_report_grounding(_COMPACT_SUMMARY, draft, plan=plan).passed
    assert validate_final_report_grounding(
        "Doanh thu kỳ tháng 10 tăng 250.", draft, plan=plan
    ).code == "unsupported_claim"


def test_final_grounding_empty_raw_compare_uses_query_periods(raw_report):
    plan, draft = raw_report
    for result in draft.evidence.domain_results:
        result.rows.clear()
    summary = _COMPACT_SUMMARY.replace("Sales 2 dòng", "Sales 0 dòng")
    assert validate_final_report_grounding(summary, draft, plan=plan).passed
    assert validate_final_report_grounding(_COMPACT_SUMMARY, draft, plan=plan).code == "unsupported_claim"
