"""#146: Business Insights trong draft sau Gate 1 và review từng insight ở Gate 2 (không gọi provider).

Port từ test của Kim (952c126 / a880b31, nhánh feat/claim-level-grounding), sửa theo develop:
publish chỉ lấy insight đã verified; còn insight chưa verify → approve 422 (Gate 2), không có repository CAS.
"""

import asyncio
import json
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage
from pydantic import ValidationError

from src.agents.plan_builder import PlanBuildResult
from src.models.schemas import PlannerStatus, QueryPlanStatus, ReportDecision, TicketCreate
from src.services import business_insights
from src.services.business_insights import BusinessInsightService, insight_content_hash
from src.services.db_connectors import QueryResult
from src.services.llm import LLMBudgetExceededError
from src.services.report_regeneration import ReportRegenerationError, ReportRegenerationResult
from src.services.ticket_repository import record_from_json, record_to_json
from src.services.ticket_service import (
    InMemoryTicketRepository,
    InvalidTicketRequestError,
    TicketConflictError,
    TicketService,
)
from tests.test_services.test_analytical_facts import _plan, _query_result
from tests.test_services.ticket_support import ANA, APPROVE, MGR, QUESTION, FakePlanner

INTENTS = ["query_metric", "compare_period", "compare_period_two_domains",
           "rank_metric", "filter_metric", "trend_analysis", "UC03"]


def _reply(messages):
    claim_refs = list(json.loads(messages[1].content)["verified_claims"])
    return AIMessage(content=json.dumps({"insights": [
        {"text": "Cần đối chiếu thêm.", "claim_refs": claim_refs[:1]},
        {"text": "Nên xem thêm kỳ trước.", "claim_refs": claim_refs[-1:]},
    ]}))


def _varied_query_result(domain, sql, *, params):
    existing = _query_result(domain, sql, params=params)
    first = dict(existing.rows[0])
    amount_key = "ad_spend" if domain == "marketing" else "reconciled_revenue"
    # Chuỗi thời gian / so sánh campaign có operand khác nhau → catalog có claim.
    second = dict(first, campaign_id="tt_other")
    if amount_key in first:
        first[amount_key] *= int(params["period"][-2:]) if domain == "marketing" else 3
        second[amount_key] *= 2
    return QueryResult(domain, existing.columns, [first, second], 2, 1)


async def _approve_plan(plan, insights, *, report_reviser=None):
    plan = plan.model_copy(update={"status": QueryPlanStatus.AWAITING_APPROVAL})
    bindings = {q.query_id: {"period": q.period} for q in plan.queries}
    service = TicketService(
        InMemoryTicketRepository(),
        FakePlanner(PlanBuildResult(status=PlannerStatus.READY, plan=plan, bindings=bindings)),
        business_insights=insights,
        report_reviser=report_reviser or Mock(regenerate=AsyncMock(side_effect=AssertionError("no reviser"))),
    )
    connector = Mock(run_query=Mock(side_effect=_varied_query_result))
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    record = await service.decide_plan(record.ticket.ticket_id, APPROVE, ANA, connector)
    assert record.ticket.status == "awaiting_report_review"
    return record, service, connector


async def _enabled(case="query_metric", **kwargs):
    llm = Mock(ainvoke=AsyncMock(side_effect=_reply))
    record, service, connector = await _approve_plan(_plan(case), BusinessInsightService(timeout=1, llm=llm), **kwargs)
    return record, service, connector, llm


def _review(revision, action, **fields):
    return ReportDecision(action="revise", revision=1, report_revision=revision,
                          insight_review={"action": action, **fields})


def _verify(item, **override):
    fields = {"insight_id": item.insight_id, "content_hash": item.content_hash, "evidence_refs": item.claim_refs}
    return _review(item.report_revision, "verify", **{**fields, **override})


def _approve(revision):
    return ReportDecision(action="approve", revision=1, report_revision=revision)


# ----- cờ tắt: y hệt develop -----


async def test_flag_off_keeps_draft_and_published_report_unchanged():
    record, service, _ = await _approve_plan(_plan("UC03"), None)
    assert record.draft_report.business_insights is None
    dumped = record.draft_report.model_dump(mode="json")
    assert "business_insights" not in dumped
    # Không có insight → approve không cần report_revision (như trước #146).
    published = await service.decide_report(
        record.ticket.ticket_id, ReportDecision(action="approve", revision=1), ANA,
    )
    assert published.ticket.status == "published"
    assert published.published_report.business_insights is None
    assert "business_insights" not in published.published_report.model_dump(mode="json")
    assert "business_insights" not in record_to_json(published)["published_report"]


async def test_flag_off_rejects_insight_review_and_evidence():
    record, service, _ = await _approve_plan(_plan("query_metric"), None)
    with pytest.raises(InvalidTicketRequestError):
        await service.decide_report(record.ticket.ticket_id, _review(1, "remove"), ANA)
    with pytest.raises(TicketConflictError):
        service.insight_evidence(record.ticket.ticket_id, ANA)


# ----- Gate 1: tạo insight, lỗi không chặn -----


@pytest.mark.parametrize("case", INTENTS)
async def test_gate1_binds_insights_and_verified_publish_for_every_intent(case):
    baseline, _, _ = await _approve_plan(_plan(case), None)
    record, service, connector, llm = await _enabled(case)
    draft = record.draft_report
    assert draft.summary_text == baseline.draft_report.summary_text
    assert draft.evidence == baseline.draft_report.evidence
    first, second = draft.business_insights.insights
    for item in (first, second):
        assert item.insight_id and item.report_revision == 1 and item.review_status == "pending"
        assert item.content_hash == insight_content_hash(item)
        assert {op.claim_ref for op in item.operands} == set(item.claim_refs)
        assert all(op.subject and op.metric and op.periods for op in item.operands)
    # round-trip qua Postgres JSON giữ nguyên insight
    assert record_from_json(record_to_json(record)).draft_report == draft

    evidence = service.insight_evidence(record.ticket.ticket_id, ANA)
    assert evidence["report_revision"] == 1 and evidence["evidence_id"] == draft.business_insights.evidence_id
    assert set(first.claim_refs) <= evidence["verified_claims"].keys()

    ticket_id = record.ticket.ticket_id
    verified = await service.decide_report(ticket_id, _verify(first, reason="Đã đối chiếu."), ANA)
    reviewed = verified.draft_report.business_insights.insights[0]
    assert verified.draft_report.revision == 1
    assert reviewed.review_status == "verified"
    assert reviewed.verification.verified_by == ANA.user_id
    assert reviewed.verification.content_hash == first.content_hash
    assert reviewed.verification.verified_at.utcoffset() is not None

    if draft.summary_text is None:  # draft không qua Number check: approve cần edited_summary, ngoài phạm vi #146
        return
    # còn 1 insight pending → approve bị chặn, ticket không đổi
    assert service.view(verified, ANA).insight_gate.model_dump() == {"total": 2, "publishable": 1, "blocking": 1}
    with pytest.raises(InvalidTicketRequestError, match="1/2"):
        await service.decide_report(ticket_id, _approve(1), ANA)
    assert service.get(ticket_id, ANA).ticket.status == "awaiting_report_review"
    await service.decide_report(ticket_id, _verify(second), ANA)
    published = await service.decide_report(ticket_id, _approve(1), ANA)
    assert published.ticket.status == "published"
    assert published.published_report.summary_text == draft.summary_text
    fields = {"insight_id", "text", "next_analysis", "claim_refs", "operands"}
    assert [item.model_dump() for item in published.published_report.business_insights] == [
        first.model_dump(include=fields), second.model_dump(include=fields),
    ]
    assert connector.run_query.call_count == len(record.plan.queries)
    llm.ainvoke.assert_awaited_once()


@pytest.mark.parametrize("failure", ["timeout", "provider", "quota", "schema", "unknown_ref", "empty", "stub", "crash"])
async def test_insight_failure_does_not_block_gate2(failure, monkeypatch):
    llm = Mock(ainvoke=AsyncMock())
    service = BusinessInsightService(timeout=0.1, llm=llm)
    if failure == "timeout":
        async def slow(_):
            await asyncio.sleep(10)

        llm.ainvoke.side_effect = slow
    elif failure == "provider":
        llm.ainvoke.side_effect = RuntimeError("provider failure")
    elif failure == "quota":
        monkeypatch.setattr(business_insights, "get_llm", Mock(return_value=Mock(bind=Mock(return_value=llm))))
        monkeypatch.setattr(business_insights.llm_budget, "consume", Mock(side_effect=LLMBudgetExceededError))
        service = BusinessInsightService(timeout=0.1)
    elif failure == "stub":
        monkeypatch.setattr(business_insights, "get_llm", Mock(side_effect=AssertionError("unexpected provider")))
        service = BusinessInsightService(timeout=1, stub=True)
    elif failure == "crash":
        # Lỗi ngoài generate (vd bug khi bind) cũng không được làm hỏng Gate 1.
        service = Mock(generate=AsyncMock(side_effect=RuntimeError("bug")))
    else:
        llm.ainvoke.return_value = AIMessage(content={
            "schema": '{"insights":[{"text":"Missing reference"}]}',
            "unknown_ref": '{"insights":[{"text":"Unknown reference","claim_refs":["other-draft"]}]}',
            "empty": '{"insights":[]}',
        }[failure])

    record, _, _ = await _approve_plan(_plan("query_metric"), service)
    assert record.ticket.status == "awaiting_report_review"
    assert record.draft_report.summary_text
    assert record.draft_report.business_insights is None


# ----- Gate 2 review -----


async def test_stale_report_revision_is_conflict_and_review_requires_revision():
    record, service, _, _ = await _enabled()
    ticket_id = record.ticket.ticket_id
    item = record.draft_report.business_insights.insights[0]
    edited = await service.decide_report(ticket_id, _review(1, "edit", insight_id=item.insight_id,
                                                          text="Đã sửa.", claim_refs=item.claim_refs), ANA)
    assert edited.draft_report.revision == 2
    with pytest.raises(TicketConflictError):
        await service.decide_report(ticket_id, _verify(item), ANA)  # report_revision=1 cũ
    with pytest.raises(TicketConflictError):
        await service.decide_report(ticket_id, _approve(1), ANA)
    # Draft có insight: approve thiếu report_revision → 422
    with pytest.raises(InvalidTicketRequestError):
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1), ANA)
    with pytest.raises(ValidationError):
        ReportDecision(action="revise", revision=1, insight_review={"action": "remove"})
    with pytest.raises(ValidationError):
        ReportDecision(action="approve", revision=1, report_revision=1, insight_review={"action": "remove"})
    with pytest.raises(ValidationError):
        _review(1, "regenerate")  # thiếu feedback


async def test_verify_with_wrong_hash_or_refs_is_rejected():
    record, service, _, _ = await _enabled()
    ticket_id = record.ticket.ticket_id
    item = record.draft_report.business_insights.insights[0]
    with pytest.raises(InvalidTicketRequestError):
        await service.decide_report(ticket_id, _verify(item, content_hash="0" * 64), ANA)
    with pytest.raises(InvalidTicketRequestError):
        await service.decide_report(ticket_id, _verify(item, evidence_refs=["other"]), ANA)
    with pytest.raises(InvalidTicketRequestError):
        await service.decide_report(ticket_id, _verify(item, insight_id="missing"), ANA)
    with pytest.raises(ValidationError):
        _verify(item, content_hash="not-a-hash")
    assert service.get(ticket_id, ANA).draft_report.business_insights.insights[0].review_status == "pending"


async def test_edit_invalidates_verification_and_publish_uses_edited_text():
    record, service, _, llm = await _enabled()
    ticket_id = record.ticket.ticket_id
    item = record.draft_report.business_insights.insights[0]
    await service.decide_report(ticket_id, _verify(item), ANA)
    with pytest.raises(InvalidTicketRequestError):
        await service.decide_report(ticket_id, _review(1, "edit", insight_id=item.insight_id,
                                                      text="Đã sửa.", claim_refs=["alien-ref"]), ANA)
    edited = await service.decide_report(ticket_id, _review(1, "edit", insight_id=item.insight_id,
                                                          text="Đã sửa.", claim_refs=item.claim_refs), ANA)
    current = edited.draft_report.business_insights.insights[0]
    assert current.insight_id == item.insight_id and current.text == "Đã sửa."
    assert current.report_revision == 2 and current.content_hash != item.content_hash
    assert current.review_status == "pending" and current.verification is None
    # bản sửa chưa verify (insight kia cũng về pending) → approve bị chặn; verify bản sửa + bỏ insight kia
    with pytest.raises(InvalidTicketRequestError, match="2/2"):
        await service.decide_report(ticket_id, _approve(2), ANA)
    other = edited.draft_report.business_insights.insights[1]
    removed = await service.decide_report(ticket_id, _review(2, "remove", insight_id=other.insight_id), ANA)
    await service.decide_report(ticket_id, _verify(removed.draft_report.business_insights.insights[0]), ANA)
    published = await service.decide_report(ticket_id, _approve(3), ANA)
    assert [i.text for i in published.published_report.business_insights] == ["Đã sửa."]
    llm.ainvoke.assert_awaited_once()


async def test_unverified_insights_block_approve_and_remove_all_publishes_baseline():
    record, service, _, _ = await _enabled()
    ticket_id = record.ticket.ticket_id
    with pytest.raises(InvalidTicketRequestError, match="2/2"):
        await service.decide_report(ticket_id, _approve(1), ANA)
    assert service.get(ticket_id, ANA).published_report is None

    record, service, _, _ = await _enabled()
    ticket_id = record.ticket.ticket_id
    removed = await service.decide_report(ticket_id, _review(1, "remove"), ANA)
    assert removed.draft_report.revision == 2 and removed.draft_report.business_insights.insights == ()
    result = await service.decide_report(ticket_id, _approve(2), ANA)
    assert result.published_report.business_insights is None
    assert result.published_report.summary_text == record.draft_report.summary_text


async def test_unsupported_or_tampered_insight_cannot_be_verified_or_published():
    record, service, _, _ = await _enabled()
    ticket_id = record.ticket.ticket_id
    item = record.draft_report.business_insights.insights[0]
    verified = await service.decide_report(ticket_id, _verify(item), ANA)
    draft = verified.draft_report
    tampered = draft.business_insights.insights[0].model_copy(update={"text": "Tampered"})
    draft.business_insights = draft.business_insights.model_copy(update={"insights": (tampered,)})
    with pytest.raises(InvalidTicketRequestError):
        await service.decide_report(ticket_id, _verify(tampered), ANA)
    # receipt của bản bị sửa lén không còn khớp → chặn approve (trước đây: bỏ im lặng)
    with pytest.raises(InvalidTicketRequestError, match="1/1"):
        await service.decide_report(ticket_id, _approve(1), ANA)

    record, service, _, _ = await _enabled()
    draft = record.draft_report
    bad = draft.business_insights.insights[0].model_copy(update={"verdict": "unsupported"})
    draft.business_insights = draft.business_insights.model_copy(update={"insights": (bad,)})
    with pytest.raises(InvalidTicketRequestError):
        await service.decide_report(record.ticket.ticket_id, _verify(bad), ANA)


@pytest.mark.parametrize("outcome", ["ready", "provider_error"])
async def test_regenerate_uses_saved_evidence_and_keeps_previous_on_failure(outcome):
    record, service, connector, llm = await _enabled("trend_analysis")
    decision = ReportDecision(action="revise", revision=1, report_revision=1, feedback="Tập trung vào thay đổi",
                              insight_review={"action": "regenerate"})
    ticket_id = record.ticket.ticket_id
    before = record.draft_report
    if outcome == "ready":
        updated = await service.decide_report(ticket_id, decision, ANA)
        assert updated.draft_report.revision == 2
        assert updated.draft_report.evidence == before.evidence
        assert updated.draft_report.summary_text == before.summary_text
        payload = json.loads(llm.ainvoke.call_args.args[0][1].content)
        assert payload["analyst_feedback"] == "Tập trung vào thay đổi"
        assert len(payload["current_insights"]) == 2
    else:
        llm.ainvoke.side_effect = RuntimeError("provider failure")
        with pytest.raises(ReportRegenerationError):
            await service.decide_report(ticket_id, decision, ANA)
        assert service.get(ticket_id, ANA).draft_report == before
    assert connector.run_query.call_count == len(record.plan.queries)
    assert llm.ainvoke.await_count == 2


async def test_feedback_revise_keeps_insights_bound_to_new_revision():
    reviser = Mock(regenerate=AsyncMock())
    record, service, _, _ = await _enabled("UC03", report_reviser=reviser)  # báo cáo chỉ số có lời khoá: không viết lại
    draft = record.draft_report
    reviser.regenerate.return_value = ReportRegenerationResult(
        status="ready", draft=draft.model_copy(update={"business_insights": None}), revision=2,
    )
    item = draft.business_insights.insights[0]
    ticket_id = record.ticket.ticket_id
    await service.decide_report(ticket_id, _verify(item), ANA)
    revised = await service.decide_report(ticket_id, ReportDecision(
        action="revise", revision=1, report_revision=1, feedback="Viết ngắn gọn hơn",
    ), ANA)
    insights = revised.draft_report.business_insights.insights
    assert revised.draft_report.revision == 2
    assert [i.text for i in insights] == [i.text for i in draft.business_insights.insights]
    assert all(i.report_revision == 2 and i.review_status == "pending" for i in insights)
