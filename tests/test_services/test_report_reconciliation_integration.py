"""Exercise the real report adapter and generator at the reconciliation boundary."""

from pathlib import Path
from unittest.mock import Mock

import pytest
import yaml

from src.models.schemas import DomainResult, DraftReport, EvidenceBundle, QueryPlan
from src.services.reconciliation import ReconciliationEngine
from src.services.report_builder_adapter import ReportBuilderAdapter
from src.services.report_generator import InvalidEvidenceError

ROOT = Path(__file__).resolve().parents[2]

# Contract-facing ROAS and flags from docs/uc03_specification.md. The fixtures
# replay precomputed values so the tests do not duplicate C's business rules.
OCTOBER_KPIS = {
    "fb_prospect": (5.0, 0.0, False, True, False),
    "fb_ret": (6.0, 4.67, True, False, False),
    "gg_brand": (3.5, 2.98, False, False, False),
    "tt_awareness": (6.5, 2.6, True, True, True),
}
KPI_FIELDS = ("reported_roas", "reconciled_roas", "reported_high", "reconciled_low", "flagged")


@pytest.fixture(params=["B04_01", "B04_02"])
def golden_handoff(request):
    b04 = yaml.safe_load((ROOT / "golden/b04_uc03_evaluation_cases.yaml").read_text(encoding="utf-8"))
    b04_case = next(case for case in b04["cases"] if case["id"] == request.param)
    expected = b04_case["expected"]
    golden = yaml.safe_load((ROOT / "golden/uc03_cases.yaml").read_text(encoding="utf-8"))
    case = next(case for case in golden["cases"] if case["id"] == b04_case["sql_golden_ref"])
    manifest = yaml.safe_load((ROOT / "catalog/template_manifest.yaml").read_text(encoding="utf-8"))
    templates = {template["domain"]: template for template in manifest["templates"]}
    period = b04_case["ticket"]["period_hint"]
    plan = QueryPlan.model_validate(
        {
            "status": "awaiting_approval",
            "revision": 3,
            "domains": expected["domains"],
            "metrics": ["reported_roas", "reconciled_roas"],
            "operations": [
                {"op": "aggregate", "args": {"by": ["period", "campaign_id"]}},
                {"op": "join", "args": {"on": ["period", "campaign_id"], "how": "left"}},
                {"op": "ratio", "args": {"name": "reported_roas", "num": "attributed_revenue", "den": "ad_spend"}},
                {"op": "ratio", "args": {"name": "reconciled_roas", "num": "reconciled_revenue", "den": "ad_spend"}},
                {"op": "flag_roas_gap", "args": {}},
            ],
            "params": {**case["params"], "attribution": "linear", "currency": "VND"},
            "summary": b04_case["ticket"]["question"],
            "queries": [
                {
                    "query_id": template["demo_query_id"],
                    "domain": domain,
                    "period": period,
                    "template_id": template["template_id"],
                    "template_version": template["template_version"],
                    "source": template["source"],
                    "kind": template["kind"],
                    "sql": (ROOT / case["queries"][domain]).read_text(encoding="utf-8"),
                    "est_cost": {"rows_scanned": 0},
                }
                for domain, template in templates.items()
            ],
        }
    )
    results = [
        DomainResult(
            query_id=query.query_id,
            domain=query.domain,
            status="ok",
            columns=templates[query.domain]["output"],
            rows=[
                [row[column] for column in templates[query.domain]["output"]]
                for row in case["expected_by_domain"][query.domain]
            ],
            elapsed_ms=5,
        )
        for query in plan.queries
    ]
    evidence = EvidenceBundle.model_validate(
        {
            "plan_revision": plan.revision,
            "domain_results": results,
            "rows": [
                {
                    **row,
                    **dict(zip(KPI_FIELDS, OCTOBER_KPIS[row["campaign_id"]], strict=True)),
                    "currency": plan.params.currency,
                }
                for row in case["expected_joined"]
            ],
            "thresholds": {
                period: {
                    "reported_roas_median": expected["median_reported_roas"],
                    "low_ratio": plan.params.low_ratio,
                    "campaigns_with_spend": expected["campaigns_with_spend"],
                }
            },
            "checks": {"grain": "pass", "number": "skipped"},
        }
    )
    return plan, results, evidence, expected["flagged_campaign_ids"]


@pytest.fixture(params=["fake", "real-c"])
def reconcile(request, golden_handoff):
    if request.param == "real-c":
        return Mock(wraps=ReconciliationEngine().reconcile)
    _, _, evidence, _ = golden_handoff
    return Mock(return_value=evidence)


def test_uc03_golden_reconciliation_handoff(golden_handoff, reconcile):
    plan, results, expected_evidence, flagged_ids = golden_handoff
    before = expected_evidence.model_dump()

    draft = ReportBuilderAdapter(reconcile).build(plan, results)

    reconcile.assert_called_once_with(plan, results)
    assert isinstance(draft, DraftReport)
    assert DraftReport.model_validate_json(draft.model_dump_json()) == draft
    actual = draft.evidence.model_dump()
    actual_rows = actual.pop("rows")
    expected_rows = before["rows"]
    assert actual.pop("checks") == {"grain": "pass", "number": "pass"}
    assert actual == {key: value for key, value in before.items() if key not in {"rows", "checks"}}
    assert draft.evidence.checks.number == "pass"
    for actual_row, expected_row in zip(actual_rows, expected_rows, strict=True):
        # The spec lists Reconciled ROAS to two decimals. Compare within
        # half a display unit without rounding the engine's evidence.
        expected_roas = expected_row["reconciled_roas"]
        assert actual_row.pop("reconciled_roas") == pytest.approx(expected_roas, abs=0.005)
        assert actual_row == {key: value for key, value in expected_row.items() if key != "reconciled_roas"}
    assert expected_evidence.model_dump(exclude={"checks"}) == {
        key: value for key, value in before.items() if key != "checks"
    }
    assert [row.campaign_id for row in draft.evidence.rows if row.flagged] == flagged_ids
    assert draft.summary_text is not None
    assert "Kỳ 2026-10:" in draft.summary_text
    assert "Reconciled ROAS nhỏ hơn 0.7 × Reported ROAS" in draft.summary_text
    if flagged_ids:
        assert "TikTok Awareness (tt_awareness): Reported ROAS 6.5, Reconciled ROAS 2.6." in draft.summary_text
        for row in expected_evidence.rows:
            if row.campaign_id not in flagged_ids:  # chỉ được nhắc ở dòng "chênh lớn nhất", ghi rõ là không có cờ
                told = [line for line in draft.summary_text.split("\n") if f"({row.campaign_id})" in line]
                assert all("không đánh cờ" in line for line in told) and bool(told) == (row.campaign_id == "fb_prospect")
    else:
        assert "Không có campaign thỏa tiêu chí UC03." in draft.summary_text
    assert "(email_organic)" not in draft.summary_text


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"thresholds": None}, "Threshold periods"),
        ({"rows": [], "checks": {"grain": "fail", "number": "skipped"}}, "grain"),
    ],
)
def test_rejects_evidence_unsuitable_for_draft(golden_handoff, changes, message):
    plan, results, evidence, _ = golden_handoff
    rejected = EvidenceBundle.model_validate({**evidence.model_dump(), **changes})
    reconcile = Mock(return_value=rejected)

    with pytest.raises(InvalidEvidenceError, match=message):
        ReportBuilderAdapter(reconcile).build(plan, results)

    reconcile.assert_called_once_with(plan, results)


def test_plan_without_flag_operation_cannot_produce_uc03_draft(golden_handoff):
    plan, results, evidence, _ = golden_handoff
    plan_data = plan.model_dump()
    plan_data["operations"] = [op for op in plan_data["operations"] if op["op"] != "flag_roas_gap"]
    plan_data["params"]["low_ratio"] = None
    plan = QueryPlan.model_validate(plan_data)
    evidence_data = evidence.model_dump()
    evidence_data["thresholds"] = None
    for row in evidence_data["rows"]:
        for flag in ("reported_high", "reconciled_low", "flagged"):
            row[flag] = None
    reconcile = Mock(return_value=EvidenceBundle.model_validate(evidence_data))

    with pytest.raises(InvalidEvidenceError, match="requires a two-domain flag_roas_gap plan"):
        ReportBuilderAdapter(reconcile).build(plan, results)

    reconcile.assert_called_once_with(plan, results)
