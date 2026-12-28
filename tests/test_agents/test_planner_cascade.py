"""Planner cascade (PLANNER_CASCADE_MODEL): cheap model first, strong model only on ask-back or broken output."""

import json
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents.planner import DEFAULT_CASCADE_MODEL, PlannerError, PlannerTicket, analyze_ticket

READY = {
    "status": "ready",
    "intent": "UC03",
    "domains": ["marketing", "sales"],
    "metrics": ["reported_roas", "reconciled_roas"],
    "filters": {"period_start": "2026-10-01", "period_end": "2026-11-01"},
}
ASK = {"status": "needs_clarification", "intent": None, "domains": [], "metrics": [], "filters": None,
       "suggestions": ["Bạn muốn xem kỳ nào?"]}
UNSUP = {"status": "unsupported", "intent": None, "domains": [], "metrics": [], "filters": None, "suggestions": []}
TICKET = PlannerTicket(question="Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?")


def client(*outputs):
    return Mock(ainvoke=AsyncMock(side_effect=[AIMessage(content=json.dumps(o) if isinstance(o, dict) else o)
                                               for o in outputs]))


@pytest.fixture
def models(monkeypatch):
    """Route get_llm by model: None -> cheap client, "strong" -> strong client. Returns the two clients via dict."""
    clients = {}

    def factory(task, *, max_retries=None, model=None):
        return Mock(bind=Mock(return_value=clients[model or "cheap"]))

    monkeypatch.setattr("src.agents.planner.get_llm", factory)
    return clients


async def test_cascade_on_by_default_with_gpt_41_mini(models, monkeypatch):
    monkeypatch.delenv("PLANNER_CASCADE_MODEL", raising=False)
    models["cheap"], models[DEFAULT_CASCADE_MODEL] = client(ASK), client(READY)
    assert DEFAULT_CASCADE_MODEL == "gpt-4.1-mini"
    run = await analyze_ticket(TICKET)
    assert run.analysis.status == "ready"


async def test_empty_setting_turns_cascade_off(models, monkeypatch):
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "")
    models["cheap"], models["strong"] = client(ASK), client(READY)
    run = await analyze_ticket(TICKET)
    assert run.analysis.status == "needs_clarification"
    models["strong"].ainvoke.assert_not_awaited()


async def test_ready_answer_is_not_escalated(models, monkeypatch):
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "strong")
    models["cheap"], models["strong"] = client(READY), client(READY)
    run = await analyze_ticket(TICKET)
    assert run.analysis.status == "ready"
    models["strong"].ainvoke.assert_not_awaited()


async def test_unsupported_answer_is_not_escalated(models, monkeypatch):
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "strong")
    monkeypatch.setenv("PLANNER_REFUSAL_VERIFIER", "0")
    models["cheap"], models["strong"] = client(UNSUP), client(READY)
    run = await analyze_ticket(TICKET)
    assert run.analysis.status == "unsupported"
    models["strong"].ainvoke.assert_not_awaited()


async def test_ask_back_escalates_and_strong_answer_wins(models, monkeypatch):
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "strong")
    models["cheap"], models["strong"] = client(ASK), client(READY)
    run = await analyze_ticket(TICKET)
    assert run.analysis.status == "ready"
    assert models["strong"].ainvoke.await_count == 1
    # the strong model gets a fresh message list, not the cheap model's retry notes
    cheap_messages = models["cheap"].ainvoke.await_args.args[0]
    assert models["strong"].ainvoke.await_args.args[0] == cheap_messages


async def test_broken_output_escalates(models, monkeypatch):
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "strong")
    models["cheap"], models["strong"] = client("not json", "still not json"), client(READY)
    run = await analyze_ticket(TICKET)
    assert run.analysis.status == "ready"


async def test_strong_failure_on_ask_back_keeps_cheap_answer(models, monkeypatch):
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "strong")
    models["cheap"], models["strong"] = client(ASK), client("x", "y")
    run = await analyze_ticket(TICKET)
    assert run.analysis.status == "needs_clarification"


async def test_strong_failure_after_broken_output_raises(models, monkeypatch):
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "strong")
    models["cheap"], models["strong"] = client("x", "y"), client("x", "y")
    with pytest.raises(PlannerError, match="invalid_planner_output"):
        await analyze_ticket(TICKET)


async def test_injected_llm_is_never_escalated(models, monkeypatch):
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "strong")
    models["strong"] = client(READY)
    run = await analyze_ticket(TICKET, llm=client(ASK))
    assert run.analysis.status == "needs_clarification"
    models["strong"].ainvoke.assert_not_awaited()


async def test_refusal_verifier_zero_turns_it_off(models, monkeypatch):
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "strong")
    monkeypatch.setenv("PLANNER_REFUSAL_VERIFIER", "0")
    models["cheap"], models["strong"] = client(UNSUP), client({"verdict": "needs_info", "reason": "x"}, ASK)
    run = await analyze_ticket(TICKET)
    assert run.analysis.status == "unsupported"
    models["strong"].ainvoke.assert_not_awaited()


async def test_refusal_verifier_on_by_default_out_of_scope_keeps_refusal(models, monkeypatch):
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "strong")
    monkeypatch.delenv("PLANNER_REFUSAL_VERIFIER", raising=False)
    models["cheap"], models["strong"] = client(UNSUP), client({"verdict": "out_of_scope", "reason": "x"})
    run = await analyze_ticket(TICKET)
    assert run.analysis.status == "unsupported"
    assert models["strong"].ainvoke.await_count == 1  # verifier only, no re-plan


async def test_refusal_verifier_needs_info_replans_on_strong(models, monkeypatch):
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "strong")
    monkeypatch.setenv("PLANNER_REFUSAL_VERIFIER", "1")
    models["cheap"], models["strong"] = client(UNSUP), client({"verdict": "needs_info", "reason": "x"}, ASK)
    run = await analyze_ticket(TICKET)
    assert run.analysis.status == "needs_clarification"
    assert models["strong"].ainvoke.await_count == 2


async def test_refusal_verifier_broken_output_keeps_refusal(models, monkeypatch):
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "strong")
    monkeypatch.setenv("PLANNER_REFUSAL_VERIFIER", "1")
    models["cheap"], models["strong"] = client(UNSUP), client("not json")
    run = await analyze_ticket(TICKET)
    assert run.analysis.status == "unsupported"


@pytest.mark.real_coverage  # the data holds October in exactly one year
async def test_a_did_you_mean_is_not_escalated(models, monkeypatch):
    """Only the year is missing and code has filled it in: the strong model would end at the same question 3 s later."""
    monkeypatch.setenv("PLANNER_CASCADE_MODEL", "strong")
    monkeypatch.setenv("PLANNER_CODE_DECIDES", "1")
    spend = {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
             "filters": {"period_start": "2026-10-01", "period_end": "2026-11-01"}}
    match = {"verdict": "match", "metric": "ad_spend", "quote": None}
    models["cheap"], models["strong"] = client(spend, match), client(spend, match)
    run = await analyze_ticket(PlannerTicket(question="chi phí quảng cáo tháng 10"))
    assert (run.analysis.status, run.analysis.proposed is not None) == ("needs_clarification", True)
    models["strong"].ainvoke.assert_not_awaited()
