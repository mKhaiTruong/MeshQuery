"""Issue #116 (1/4): verify existing audit events and quota denial without a live LLM/DB.

Service scenarios inject scripted collaborators. HTTP scenarios use the existing
real_llm_env/llm/set_cap fixtures: real routing and budget, fake provider and connector.
Missing audit fields are documented in the report, not added to production here.
"""

import logging
import re

import pytest

from src.api import routes
from src.main import LOG_FORMAT
from src.models.schemas import PlanDecision, ReportDecision, TicketCreate
from src.services.ticket_repository import record_to_json
from src.services.ticket_service import PlanRevisionError, TicketConflictError
from tests.test_api.test_llm_rate_limit import _seed_proposal_ticket
from tests.test_api.test_ticket_gates import ANALYST, ANALYST_MKT, MANAGER, QUESTION
from tests.test_services.test_ticket_service import (
    ANA,
    APPROVE,
    MGR,
    FakeConnector,
    FakeReviser,
    _service,
    needs_clarification,
    ready,
    regenerated,
    unsupported,
)

PRIVATE_FEEDBACK = "Nội dung riêng tư dùng kiểm tra audit 116"
AUDIT_LOGGERS = {"ai20k.tickets", "ai20k.api"}


def _event(caplog, prefix):
    matches = [r for r in caplog.records if r.name in AUDIT_LOGGERS and r.getMessage().startswith(prefix)]
    assert len(matches) == 1, [r.getMessage() for r in matches]
    entry = matches[0]
    assert entry.created > 0
    # Timestamp is supplied by the configured formatter, not by a durable event table.
    assert re.match(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2},\d{3} ", logging.Formatter(LOG_FORMAT).format(entry))
    return entry.getMessage()


def _private_content_absent(caplog):
    messages = "\n".join(r.getMessage() for r in caplog.records if r.name in AUDIT_LOGGERS)
    for value in (QUESTION, PRIVATE_FEEDBACK, "SELECT 1"):
        assert value not in messages


def _snapshot():
    return {key: record_to_json(value) for key, value in routes._TICKETS.items()}


def _create(api):
    response = api.post("/api/v1/tickets", json={"question": QUESTION}, headers=MANAGER)
    assert response.status_code == 200
    return response.json()["ticket"]["ticket_id"]


def _gate1(api, ticket_id):
    response = api.post(
        f"/api/v1/tickets/{ticket_id}/plan/decision",
        json={"action": "approve", "revision": 1},
        headers=ANALYST,
    )
    assert response.status_code == 200


@pytest.mark.parametrize("outcome", [ready, needs_clarification, unsupported], ids=["ready", "clarify", "unsupported"])
async def test_audit_create_identifies_saved_ticket_and_actor(caplog, outcome):
    service = _service(outcome())
    with caplog.at_level(logging.INFO, logger="ai20k"):
        record = await service.create(TicketCreate(question=QUESTION), MGR)

    message = _event(caplog, "ticket created ")
    assert f"id={record.ticket.ticket_id}" in message
    assert f"by={MGR.user_id}" in message
    assert f"status={record.ticket.status}" in message
    assert service.store.get(record.ticket.ticket_id) is record
    _private_content_absent(caplog)


@pytest.mark.parametrize("gate", ["gate1", "gate2"])
@pytest.mark.parametrize("action", ["approve", "revise", "reject"])
async def test_audit_each_gate_decision_records_actor_action_and_result(caplog, gate, action):
    service = _service(ready(), ready(revision=2), reviser=FakeReviser(regenerated()))
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    ticket_id = record.ticket.ticket_id
    connector = FakeConnector()
    if gate == "gate2":
        await service.decide_plan(ticket_id, APPROVE, ANA, connector)
    caplog.clear()

    body = {"action": action, "revision": 1}
    if action != "approve":
        body["feedback"] = PRIVATE_FEEDBACK
    with caplog.at_level(logging.INFO, logger="ai20k"):
        if gate == "gate1":
            await service.decide_plan(ticket_id, PlanDecision(**body), ANA, connector)
        else:
            await service.decide_report(ticket_id, ReportDecision(**body), ANA)

    message = _event(caplog, f"{gate} decision ")
    for field in (f"id={ticket_id}", f"by={ANA.user_id}", "role=analyst", f"action={action}"):
        assert field in message
    expected_status = (
        "rejected"
        if action == "reject"
        else "awaiting_plan_approval"
        if gate == "gate1" and action == "revise"
        else "published"
        if gate == "gate2" and action == "approve"
        else "awaiting_report_review"
    )
    assert f"status={expected_status}" in message
    assert record.ticket.status == expected_status
    if action == "revise":
        detail = _event(caplog, "plan revised " if gate == "gate1" else "report revised ")
        assert "revision=1->2" in detail
    if gate == "gate1" and action == "revise":
        assert [(p.revision, p.status.value) for p in record.plan_history] == [(1, "superseded")]
    if gate == "gate2":
        assert record.draft_report is not None  # retained after publish/reject for inspection
    _private_content_absent(caplog)


async def test_audit_repeated_gate2_revise_preserves_revision_trace(caplog):
    service = _service(ready(), reviser=FakeReviser(regenerated(), regenerated()))
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    ticket_id = record.ticket.ticket_id
    await service.decide_plan(ticket_id, APPROVE, ANA, FakeConnector())
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="ai20k"):
        for revision in (1, 2):
            await service.decide_report(
                ticket_id,
                ReportDecision(action="revise", revision=1, report_revision=revision, feedback=PRIVATE_FEEDBACK),
                ANA,
            )

    revisions = [r.getMessage() for r in caplog.records if r.getMessage().startswith("report revised ")]
    assert len(revisions) == 2
    assert "revision=1->2" in revisions[0] and "revision=2->3" in revisions[1]
    assert record.draft_report.revision == 3
    assert record.plan.revision == 1  # report revision is independent of plan revision
    _private_content_absent(caplog)


async def test_audit_refused_revise_has_no_success_decision(caplog):
    service = _service(ready(), needs_clarification())
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    before = record_to_json(record)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="ai20k"), pytest.raises(PlanRevisionError):
        await service.decide_plan(
            record.ticket.ticket_id,
            PlanDecision(action="revise", revision=1, feedback=PRIVATE_FEEDBACK),
            ANA,
            FakeConnector(),
        )
    assert "revision=1 code=needs_clarification" in _event(caplog, "plan revise refused ")
    assert not any(r.getMessage().startswith("gate1 decision ") for r in caplog.records)
    assert record_to_json(record) == before
    _private_content_absent(caplog)


async def test_audit_stale_revision_has_no_completed_decision(caplog):
    service = _service(ready())
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    before = record_to_json(record)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="ai20k"), pytest.raises(TicketConflictError):
        await service.decide_plan(
            record.ticket.ticket_id, PlanDecision(action="approve", revision=2), ANA, FakeConnector()
        )
    assert not any(r.getMessage().startswith("gate1 decision ") for r in caplog.records)
    assert record_to_json(record) == before


@pytest.mark.usefixtures("real_llm_env")
@pytest.mark.parametrize("endpoint", ["plan", "plan/decision", "report/decision"])
def test_audit_domain_403_has_actor_and_http_event_without_state_change(api, llm, set_cap, caplog, endpoint):
    budget = set_cap(10)
    ticket_id = _create(api)
    if endpoint == "report/decision":
        _gate1(api, ticket_id)
    before, calls, used = _snapshot(), list(llm.calls), budget.used
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="ai20k"):
        url = f"/api/v1/tickets/{ticket_id}/{endpoint}"
        response = (
            api.get(url, headers=ANALYST_MKT)
            if endpoint == "plan"
            else api.post(url, json={"action": "approve", "revision": 1}, headers=ANALYST_MKT)
        )
    assert response.status_code == 403
    assert response.json()["code"] == "forbidden"
    denied = _event(caplog, "rbac forbidden ")
    assert f"ticket={ticket_id} user=ana_mkt" in denied and "sales" in denied
    assert f"ticket={ticket_id} status=403 code=forbidden" in _event(caplog, "api error ")
    assert (_snapshot(), llm.calls, budget.used) == (before, calls, used)
    assert not any(" decision " in r.getMessage() for r in caplog.records)
    _private_content_absent(caplog)


@pytest.mark.usefixtures("real_llm_env")
@pytest.mark.parametrize("operation", ["create", "gate1_revise", "gate2_revise"])
def test_audit_quota_429_logs_denial_without_call_or_mutation(api, llm, set_cap, caplog, operation):
    set_cap(10)
    ticket_id = None if operation == "create" else _create(api)
    if operation == "gate2_revise":
        _gate1(api, ticket_id)
    before, calls = _snapshot(), list(llm.calls)
    budget = set_cap(0)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="ai20k"):
        if operation == "create":
            response = api.post("/api/v1/tickets", json={"question": QUESTION}, headers=MANAGER)
        else:
            endpoint = "plan" if operation == "gate1_revise" else "report"
            response = api.post(
                f"/api/v1/tickets/{ticket_id}/{endpoint}/decision",
                json={"action": "revise", "revision": 1, "feedback": PRIVATE_FEEDBACK},
                headers=ANALYST,
            )
    assert response.status_code == 429
    assert response.json()["code"] == "rate_limited"
    assert f"ticket={ticket_id} reason=llm_daily_cap_reached:0" in _event(caplog, "llm daily cap reached ")
    assert f"ticket={ticket_id} status=429 code=rate_limited" in _event(caplog, "api error ")
    assert (_snapshot(), llm.calls, budget.used) == (before, calls, 0)
    assert not any(" decision " in r.getMessage() for r in caplog.records)
    _private_content_absent(caplog)


@pytest.mark.usefixtures("real_llm_env")
def test_audit_wrong_role_403_does_not_complete_decision(api, llm, set_cap, caplog):
    set_cap(10)
    ticket_id = _create(api)
    before, calls = _snapshot(), list(llm.calls)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="ai20k"):
        response = api.post(
            f"/api/v1/tickets/{ticket_id}/plan/decision",
            json={"action": "approve", "revision": 1},
            headers=MANAGER,
        )
    assert response.status_code == 403
    assert response.json()["code"] == "wrong_role"
    assert (_snapshot(), llm.calls) == (before, calls)
    assert not any(" decision " in r.getMessage() for r in caplog.records)
    # Unlike domain denial, this dependency handler currently emits no audit event.
    # Its missing actor/operation/revision is a report finding, not patched here.


@pytest.mark.usefixtures("real_llm_env")
def test_audit_proposal_confirm_logs_transition_without_spending_quota(api, llm, set_cap, caplog):
    ticket_id, _ = _seed_proposal_ticket()
    budget = set_cap(0)
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="ai20k"):
        response = api.post(f"/api/v1/tickets/{ticket_id}/clarification", json={"confirm": True}, headers=MANAGER)
    assert response.status_code == 200
    assert response.json()["ticket"]["status"] == "awaiting_plan_approval"
    assert f"id={ticket_id} metric=ad_spend" in _event(caplog, "ticket_proposal_confirmed ")
    assert budget.used == 0 and llm.calls == []
    assert routes._TICKETS[ticket_id].pending_plan is None
    _private_content_absent(caplog)
