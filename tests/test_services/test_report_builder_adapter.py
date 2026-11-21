"""Unit tests for the Gate 1 reconciliation handoff."""

from unittest.mock import Mock

import pytest

from src.models.schemas import DomainResult, DraftReport, EvidenceBundle, QueryPlan
from src.services import report_builder_adapter
from src.services.report_builder import METRIC_DEFINITIONS, ReportBuilder
from src.services.report_builder_adapter import ReportBuilderAdapter
from src.services.report_generator import InvalidEvidenceError


@pytest.fixture
def plan():
    return QueryPlan.model_validate(
        {
            "status": "awaiting_approval",
            "revision": 2,
            "domains": ["marketing", "sales"],
            "metrics": ["reported_roas", "reconciled_roas"],
            "operations": [{"op": "flag_roas_gap", "args": {}}],
            "params": {
                "period_start": "2026-10-01",
                "period_end": "2026-11-01",
                "attribution": "linear",
                "currency": "VND",
            },
            "summary": "UC03",
            "queries": [
                {
                    "query_id": f"q_{domain}_1",
                    "domain": domain,
                    "period": "2026-10",
                    "source": "postgres",
                    "template_id": template_id,
                    "template_version": 1,
                    "kind": "template",
                    "sql": "SELECT 'private query text'",
                    "est_cost": {"rows_scanned": 0},
                }
                for domain, template_id in (
                    ("marketing", "mkt_spend_by_campaign"),
                    ("sales", "sales_net_sales_by_campaign_linear"),
                )
            ],
        }
    )


@pytest.fixture
def results(plan):
    columns_by_domain = {
        "marketing": ["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"],
        "sales": ["period", "campaign_id", "reconciled_revenue"],
    }
    return tuple(
        DomainResult(
            query_id=query.query_id,
            domain=query.domain,
            status="ok",
            columns=columns_by_domain[query.domain],
            rows=[],
            elapsed_ms=1,
        )
        for query in plan.queries
    )


@pytest.fixture
def evidence(plan, results):
    return EvidenceBundle(
        plan_revision=plan.revision,
        domain_results=list(results),
        rows=[],
        checks={"grain": "pass", "number": "skipped"},
    )


def test_build_forwards_inputs_and_evidence_by_identity(plan, results, evidence, monkeypatch):
    reconcile = Mock(return_value=evidence)
    draft = DraftReport(report_id="rp_test", summary_text=None, evidence=evidence)
    generate = Mock(return_value=draft)
    monkeypatch.setattr(report_builder_adapter, "build_draft", generate)
    builder: ReportBuilder = ReportBuilderAdapter(reconcile)

    assert builder.build(plan, results) is draft

    reconcile.assert_called_once_with(plan, results)
    assert reconcile.call_args.args[0] is plan
    assert reconcile.call_args.args[1] is results
    generate.assert_called_once_with(plan, evidence)
    assert generate.call_args.args[0] is plan
    assert generate.call_args.args[1] is evidence


def test_build_uses_real_generator_without_running_queries(plan, results, evidence, monkeypatch):
    def unexpected_query(*args, **kwargs):
        pytest.fail("The adapter must use the supplied DomainResults")

    monkeypatch.setattr("src.services.executor.execute_plan", unexpected_query)
    reconcile = Mock(return_value=evidence)

    draft = ReportBuilderAdapter(reconcile).build(plan, results)

    reconcile.assert_called_once_with(plan, results)
    assert isinstance(draft, DraftReport)
    assert draft.evidence.plan_revision == plan.revision
    assert draft.evidence.domain_results == list(results)
    assert draft.evidence.checks.number == "skipped"


def test_invalid_evidence_propagates_from_real_generator(plan, results, evidence):
    evidence.plan_revision += 1
    reconcile = Mock(return_value=evidence)

    with pytest.raises(InvalidEvidenceError, match="revision"):
        ReportBuilderAdapter(reconcile).build(plan, results)

    reconcile.assert_called_once_with(plan, results)


def test_sources_preserve_public_metadata_without_reconciliation(plan):
    reconcile = Mock()

    sources = ReportBuilderAdapter(reconcile).sources(plan)

    assert [source.model_dump(mode="json") for source in sources] == [
        {
            "domain": domain,
            "tables": [],
            "metric_definition": METRIC_DEFINITIONS[domain],
            "template_id": template_id,
        }
        for domain, template_id in (
            ("marketing", "mkt_spend_by_campaign"),
            ("sales", "sales_net_sales_by_campaign_linear"),
        )
    ]
    reconcile.assert_not_called()
