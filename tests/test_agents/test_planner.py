"""Planner unit tests using an injected provider."""

import json
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents.planner import PlannerError, PlannerTicket, analyze_ticket


@pytest.fixture
def ticket():
    return PlannerTicket(question="Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?")


@pytest.fixture
def ready():
    return {
        "status": "ready",
        "intent": "UC03",
        "domains": ["marketing", "sales"],
        "metrics": ["reported_roas", "reconciled_roas"],
        "filters": {"period_start": "2026-10-01", "period_end": "2026-11-01"},
    }


def provider(*outputs):
    return Mock(
        ainvoke=AsyncMock(
            side_effect=[AIMessage(content=value if isinstance(value, str) else json.dumps(value)) for value in outputs]
        )
    )


async def test_valid_json_hands_analysis_to_selector(ticket, ready, monkeypatch):
    client = provider(ready)
    factory = Mock(return_value=Mock(bind=Mock(return_value=client)))
    monkeypatch.setattr("src.agents.planner.get_llm", factory)
    run = await analyze_ticket(ticket)
    assert run.analysis.status == "ready"
    assert run.analysis.filters.grain == "month"
    assert run.analysis.filters.channels is None
    assert run.analysis.model_dump(mode="json")["filters"]["period_start"] == "2026-10-01"
    assert set(run.analysis.model_dump()) == {"status", "intent", "domains", "metrics", "filters", "suggestions"}
    assert run.attempts == client.ainvoke.await_count == 1
    factory.assert_called_once_with("classify", max_retries=0)
    factory.return_value.bind.assert_called_once_with(response_format={"type": "json_object"})


async def test_malformed_json_is_retried_with_normalized_error(ticket, ready):
    client = provider("malformed private response", ready)
    run = await analyze_ticket(ticket, llm=client)
    assert run.attempts == 2
    assert run.validation_errors == ("json_invalid",)
    retry_message = client.ainvoke.await_args.args[0][-1].content
    assert "json_invalid" in retry_message
    assert "malformed private response" not in retry_message


@pytest.mark.parametrize(
    ("fields", "error"),
    [
        ({"intent": "fake_intent"}, "enum"),
        ({"metrics": ["fake_metric"]}, "unknown_metric"),
        ({"domains": ["marketing"]}, "missing_metric_domains"),
        ({"domains": ["finance"]}, "enum"),
        ({"template_id": "fake_template"}, "extra_forbidden"),
        ({"sql": "irrelevant"}, "extra_forbidden"),
    ],
)
async def test_invalid_analysis_is_retried(ticket, ready, fields, error):
    client = provider(ready | fields, ready)
    result = await analyze_ticket(ticket, llm=client)
    assert result.validation_errors == (error,)
    assert result.attempts == 2


@pytest.mark.parametrize("case", ["missing", "missing_year", "missing_comparison"])
async def test_ready_with_missing_required_period_becomes_clarification(ticket, ready, case):
    if case == "missing":
        ticket = PlannerTicket(question="Campaign nào có chênh lệch ROAS?")
        ready["filters"] = None
    elif case == "missing_year":
        ticket = PlannerTicket(question="Tháng 10, campaign nào có chênh lệch ROAS?")
    else:
        ready["intent"] = "compare_period"
    client = provider(ready)
    run = await analyze_ticket(ticket, llm=client)
    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions
    assert run.attempts == client.ainvoke.await_count == 1


async def test_explicit_period_hint_can_supply_year(ready):
    ticket = PlannerTicket(question="Campaign nào có chênh lệch ROAS?", period_hint="2026-10")
    ready["filters"]["period_end"] = "2026-10-31"
    run = await analyze_ticket(ticket, llm=provider(ready))
    assert run.analysis.status == "ready"
    assert run.analysis.filters.period_end.isoformat() == "2026-11-01"


async def test_named_month_normalizes_exclusive_end(ticket, ready):
    ready["filters"]["period_end"] = "2026-10-31"
    run = await analyze_ticket(ticket, llm=provider(ready))
    assert run.analysis.filters.period_end.isoformat() == "2026-11-01"


async def test_iso_week_can_start_in_previous_calendar_year(ready):
    ticket = PlannerTicket(question="Campaign nào có chênh lệch ROAS?", grain="week", period_hint="2026-W01")
    ready["filters"] = {"period_start": "2025-12-29", "period_end": "2026-01-04"}
    run = await analyze_ticket(ticket, llm=provider(ready))
    assert run.analysis.status == "ready"
    assert run.analysis.filters.grain == "week"
    assert run.analysis.filters.period_end.isoformat() == "2026-01-05"


async def test_clarification_keeps_suggestions():
    ticket = PlannerTicket(question="ROAS dạo này thế nào?")
    output = {"status": "needs_clarification", "suggestions": ["Bạn muốn xem kỳ nào?"]}
    run = await analyze_ticket(ticket, llm=provider(output))
    assert run.analysis.suggestions == output["suggestions"]


async def test_outside_scope():
    ticket = PlannerTicket(question="Ai trực tổng đài hôm nay?")
    run = await analyze_ticket(ticket, llm=provider({"status": "unsupported"}))
    assert run.analysis.status == "unsupported"
    assert run.analysis.filters is None
    assert run.attempts == 1


async def test_retry_stops_after_second_invalid_response(ticket, ready):
    client = provider("{bad json", ready | {"metrics": ["fake_metric"]}, ready)
    with pytest.raises(PlannerError, match="^invalid_planner_output$") as exc:
        await analyze_ticket(ticket, llm=client)
    assert exc.value.validation_errors == ("json_invalid", "unknown_metric")
    assert exc.value.attempts == client.ainvoke.await_count == 2


async def test_provider_error_is_sanitized_and_not_retried(ticket):
    client = Mock(ainvoke=AsyncMock(side_effect=RuntimeError("private provider message")))
    with pytest.raises(PlannerError, match="^provider_request_failed$") as exc:
        await analyze_ticket(ticket, llm=client)
    assert exc.value.attempts == client.ainvoke.await_count == 1
    assert exc.value.__suppress_context__
