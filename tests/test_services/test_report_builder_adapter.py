"""Unit tests for the Gate 1 reconciliation handoff."""

from unittest.mock import Mock

import pytest

from src.models.schemas import DomainResult, DraftReport, EvidenceBundle, QueryPlan
from src.services import report_builder_adapter
from src.services.metric_evidence import build_metric_evidence, build_metric_table
from src.services.metric_report import render_metric_summary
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
    assert draft.evidence.checks.number == "pass"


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


@pytest.fixture
def metric_plan():
    return QueryPlan.model_validate(
        {
            "status": "awaiting_approval",
            "revision": 3,
            "domains": ["marketing"],
            "metrics": ["ad_spend"],
            "operations": [
                {"op": "aggregate", "args": {"by": ["period", "campaign_id"]}},
                {"op": "query_metric", "args": {"metric": "ad_spend", "scope": "total"}},
            ],
            "params": {
                "period_start": "2026-10-01",
                "period_end": "2026-11-01",
                "attribution": "linear",
                "currency": "VND",
            },
            "summary": "Truy vấn ad_spend",
            "queries": [
                {
                    "query_id": "q_marketing_1",
                    "domain": "marketing",
                    "period": "2026-10",
                    "source": "postgres",
                    "template_id": "mkt_spend_by_campaign",
                    "template_version": 1,
                    "kind": "template",
                    "sql": "SELECT 1",
                    "est_cost": {"rows_scanned": 0},
                }
            ],
        }
    )


@pytest.fixture
def metric_results(metric_plan):
    query = metric_plan.queries[0]
    return (
        DomainResult(
            query_id=query.query_id,
            domain=query.domain,
            status="ok",
            columns=["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"],
            rows=[
                ["2026-10", "fb_1024", "FB Q4", "facebook", "100.10", 450],
                ["2026-10", "gg_2031", "GG Search", "google", 200, "620.5"],
            ],
            elapsed_ms=1,
        ),
    )


def test_query_metric_renders_deterministic_draft(metric_plan, metric_results, monkeypatch):
    monkeypatch.setattr(report_builder_adapter, "build_draft", Mock(side_effect=AssertionError("UC03 engine")))
    reconcile, fallback = Mock(), Mock()

    draft = ReportBuilderAdapter(reconcile, fallback=fallback).build(metric_plan, metric_results)

    expected = render_metric_summary(build_metric_evidence(metric_plan, metric_results))
    assert draft.summary_text == expected
    assert "300.10 VND" in draft.summary_text
    assert draft.report_id.startswith("rp_")
    assert draft.evidence.plan_revision == metric_plan.revision
    assert draft.evidence.domain_results == list(metric_results)
    assert draft.evidence.rows == []
    assert draft.evidence.checks.model_dump() == {"grain": "pass", "number": "pass"}
    assert draft.evidence.metric_table == build_metric_table(metric_plan, metric_results)
    assert [row.campaign_id for row in draft.evidence.metric_table.rows] == ["fb_1024", "gg_2031"]
    reconcile.assert_not_called()
    fallback.build.assert_not_called()


def test_query_metric_evidence_error_becomes_invalid_evidence(metric_plan, metric_results):
    broken = metric_results[0].model_copy(update={"status": "source_error"})

    with pytest.raises(InvalidEvidenceError, match="source_error") as exc_info:
        ReportBuilderAdapter(Mock()).build(metric_plan, (broken,))

    assert exc_info.value.__cause__ is not None


def test_uc03_plan_keeps_reconciliation_path(plan, results, evidence, monkeypatch):
    draft = DraftReport(report_id="rp_test", summary_text=None, evidence=evidence)
    monkeypatch.setattr(report_builder_adapter, "build_draft", Mock(return_value=draft))
    metric_builder = Mock(side_effect=AssertionError("metric path"))
    monkeypatch.setattr(report_builder_adapter, "build_metric_evidence", metric_builder)
    reconcile, fallback = Mock(return_value=evidence), Mock()

    assert ReportBuilderAdapter(reconcile, fallback=fallback).build(plan, results) is draft

    reconcile.assert_called_once_with(plan, results)
    fallback.build.assert_not_called()
    metric_builder.assert_not_called()
