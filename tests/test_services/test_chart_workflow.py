"""Chart choice is selected once, persisted, reviewed and frozen; no provider or Postgres required."""

import asyncio
import json

import pytest

from src.models.schemas import Operation, PlanDecision, ReportDecision, TicketCreate
from src.services import chart_selection
from src.services.chart_selection import LlmChartSelector
from src.services.db_connectors import QueryResult
from src.services.llm import LLMDailyBudget
from src.services.reconciliation import ReconciliationEngine
from src.services.report_builder_adapter import ReportBuilderAdapter
from src.services.ticket_repository import record_from_json, record_to_json
from src.services.ticket_service import InMemoryTicketRepository, TicketConflictError, TicketService
from tests.test_services.test_chart_selection import FakeChartLLM
from tests.test_services.test_ticket_service import (
    ANA,
    ANA_MKT,
    APPROVE,
    MGR,
    PUBLISH,
    QUESTION,
    FakeConnector,
    FakePlanner,
    FakeReviser,
    _clock,
    ready,
)


@pytest.fixture
def budget(monkeypatch):
    value = LLMDailyBudget(cap=10)
    monkeypatch.setattr(chart_selection, "llm_budget", value)
    return value


def workflow(llm, *, reviser=None):
    outcomes = [ready(revision=revision) for revision in (1, 2)]
    for result in outcomes:
        result.plan.operations = [Operation(op="flag_roas_gap", args={})]
        result.plan.metrics = ["reported_roas", "reconciled_roas"]
        result.plan.params.low_ratio = 0.7
    return TicketService(
        InMemoryTicketRepository(), FakePlanner(*outcomes),
        report_builder=ReportBuilderAdapter(ReconciliationEngine().reconcile),
        report_reviser=reviser or FakeReviser(),
        chart_selector=LlmChartSelector(llm, enabled=True), now=_clock(),
    )


def chart_llm(**kwargs):
    return FakeChartLLM({"chart_id": "roas:kpi", "intent": "single_value"}, **kwargs)


def connector():
    value = FakeConnector()
    rows = [row | {"campaign_name": "Synthetic", "channel": "tiktok"} for row in value.results["marketing"].rows]
    value.results["marketing"] = QueryResult("marketing", list(rows[0]), rows, len(rows), 1.0)
    return value


async def at_gate2(service):
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    await service.decide_plan(record.ticket.ticket_id, APPROVE, ANA, connector())
    assert record.ticket.status == "awaiting_report_review"
    return record


async def test_gate1_selects_once_and_gate2_publishes_the_same_choice(budget):
    llm = chart_llm()
    service = workflow(llm)
    record = await at_gate2(service)
    choice = record.draft_report.chart_choice
    assert (choice.id, choice.source) == ("roas:kpi", "llm")
    assert service.view(record, MGR).draft_report is None
    assert service.view(record, ANA).draft_report.chart_choice == choice
    await service.decide_report(record.ticket.ticket_id, PUBLISH, ANA)
    assert record.published_report.chart_choice == choice
    assert service.get(record.ticket.ticket_id, MGR).published_report.chart_choice == choice
    assert len(llm.calls) == budget.used == 1


async def test_gate2_revise_keeps_choice_even_when_reviser_rebuilds_draft_without_it(budget):
    def rebuild(draft, revision):
        from src.models.schemas import DraftReport
        from src.services.report_regeneration import ReportRegenerationResult

        new = DraftReport(report_id="rp_new", summary_text=draft.summary_text, evidence=draft.evidence)
        assert new.chart_choice is None
        return ReportRegenerationResult(status="ready", draft=new, revision=revision)

    llm = chart_llm()
    service = workflow(llm, reviser=FakeReviser(rebuild))
    record = await at_gate2(service)
    choice = record.draft_report.chart_choice
    await service.decide_report(record.ticket.ticket_id, ReportDecision(action="revise", revision=1, feedback="Shorter"), ANA)
    assert record.draft_report.revision == 2
    assert record.draft_report.chart_choice == choice
    await service.decide_report(record.ticket.ticket_id, ReportDecision(action="approve", revision=1, report_revision=2), ANA)
    assert record.published_report.chart_choice == choice
    assert len(llm.calls) == 1


async def test_replan_discards_choice_with_old_draft(budget):
    from src.services.report_regeneration import ReportRegenerationResult

    llm = chart_llm()
    service = workflow(llm, reviser=FakeReviser(ReportRegenerationResult(status="requires_replan")))
    record = await at_gate2(service)
    await service.decide_report(record.ticket.ticket_id, ReportDecision(action="revise", revision=1, feedback="New data"), ANA)
    assert record.ticket.status == "awaiting_plan_approval"
    assert record.draft_report is None
    assert len(llm.calls) == 1


async def test_codec_roundtrip_keeps_choice_and_old_tickets_without_field_load(budget):
    service = workflow(chart_llm())
    record = await at_gate2(service)
    await service.decide_report(record.ticket.ticket_id, PUBLISH, ANA)
    payload = json.loads(json.dumps(record_to_json(record)))
    restored = record_from_json(payload)
    assert restored == record
    assert restored.draft_report.chart_choice == restored.published_report.chart_choice
    del payload["draft_report"]["chart_choice"]
    del payload["published_report"]["chart_choice"]
    old = record_from_json(payload)
    assert old.draft_report.chart_choice is None
    assert old.published_report.chart_choice is None


async def test_provider_error_or_exhausted_quota_does_not_fail_an_executed_report(budget):
    llm = chart_llm(error=RuntimeError("provider unavailable"))
    service = workflow(llm)
    record = await at_gate2(service)
    assert record.draft_report.chart_choice.source == "fallback"
    await service.decide_report(record.ticket.ticket_id, PUBLISH, ANA)
    assert record.published_report.chart_choice.source == "fallback"


async def test_failed_query_does_not_select_chart(budget):
    from src.services.db_connectors import ConnectorError

    llm = chart_llm()
    service = workflow(llm)
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    connector = FakeConnector()
    connector.results["marketing"] = ConnectorError("timeout")
    await service.decide_plan(record.ticket.ticket_id, APPROVE, ANA, connector)
    assert record.ticket.status == "failed"
    assert record.draft_report is None
    assert llm.calls == []


async def test_duplicate_gate1_approvals_do_not_select_or_execute_twice(budget):
    llm = chart_llm(delay=0.01)
    service = workflow(llm)
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    fake_connector = connector()
    results = await asyncio.gather(*[
        service.decide_plan(record.ticket.ticket_id, APPROVE, ANA, fake_connector) for _ in range(2)
    ], return_exceptions=True)
    assert sum(isinstance(r, TicketConflictError) for r in results) == 1
    assert len(llm.calls) == budget.used == 1
    assert len(fake_connector.calls) == 2  # two domains, one execution


async def test_rbac_and_revision_checks_happen_before_chart_call(budget):
    from src.services.executor import ForbiddenDomainsError

    llm = chart_llm()
    service = workflow(llm)
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    with pytest.raises(ForbiddenDomainsError):
        await service.decide_plan(record.ticket.ticket_id, APPROVE, ANA_MKT, FakeConnector())
    with pytest.raises(TicketConflictError):
        await service.decide_plan(record.ticket.ticket_id, PlanDecision(action="approve", revision=99), ANA, FakeConnector())
    assert record.ticket.status == "awaiting_plan_approval"
    assert len(llm.calls) == budget.used == 0
