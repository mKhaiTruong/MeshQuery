"""Tracing (src/services/tracing.py): off = no-op, on = one span tree per ticket with input/output per node."""

import json

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from src.agents.planner import analyze_ticket
from src.agents.planner_models import PlannerTicket
from src.services import tracing

N27 = "roas bao cao google thay doi ra sao tu thang 8 den thang 11/2026?"
N27_READY = {
    "status": "ready", "intent": "trend_analysis", "domains": ["marketing"], "metrics": ["reported_roas"],
    "filters": {"grain": "month", "period_start": "2026-08-01", "period_end": "2026-12-01", "channels": ["google"]},
    "suggestions": [],
}


@pytest.fixture
def spans(monkeypatch):
    monkeypatch.setenv("PLANNER_JUNK_FILTER", "0")
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracing.use_provider(provider)
    yield exporter
    tracing.use_provider(None)


def _replay(content: dict) -> RunnableLambda:
    text = json.dumps(content)
    return RunnableLambda(lambda _messages: AIMessage(content=text))


def test_off_by_default_is_noop():
    assert tracing.enabled() is False
    assert tracing.setup_tracing() is False  # TRACING_ENABLED mặc định off
    with tracing.node("x", input={"a": 1}) as step:
        step.output("y")  # không lỗi, không ghi gì
        assert step.recording is False


async def test_ticket_is_one_tree_with_node_inputs_and_outputs(spans):
    run = await analyze_ticket(PlannerTicket(question=N27), llm=_replay(N27_READY))
    assert run.analysis.status == "ready"
    by_name = {span.name: span for span in spans.get_finished_spans()}
    root = by_name["planner.analyze_ticket"]
    assert root.attributes["input.value"] == N27
    for name in ("planner.normalize", "planner.input_guards", "planner.decode", "planner.validate_channel_scope"):
        assert by_name[name].context.trace_id == root.context.trace_id, name
    assert by_name["planner.input_guards"].attributes["output.value"] == "pass"
    assert by_name["planner.input_guards"].attributes["openinference.span.kind"] == "GUARDRAIL"
    scope = by_name["planner.validate_channel_scope"]
    assert json.loads(scope.attributes["input.value"])["channels"] == ["google"]
    assert scope.attributes["output.value"] == "true"
    assert json.loads(by_name["planner.decode"].attributes["input.value"])["intent"] == "trend_analysis"


async def test_failed_node_records_the_error(spans):
    bad = {**N27_READY, "filters": {**N27_READY["filters"], "exclude_channels": ["facebook"]}}
    with pytest.raises(Exception, match="invalid_planner_output"):
        await analyze_ticket(PlannerTicket(question=N27), llm=_replay(bad))
    errors = [span for span in spans.get_finished_spans() if span.name == "planner.validate_analysis"]
    assert errors and all(span.status.status_code.name == "ERROR" for span in errors)
    assert any("unmentioned_channel" in event.attributes.get("exception.message", "") for event in errors[0].events)


def test_long_values_are_truncated():
    text = tracing.to_trace_value("x" * 30_000)
    assert len(text) < 20_100 and text.endswith(")")


def test_parse_headers_for_mlflow_experiment():
    """Kiểm tra cờ tracing_headers tách đúng header (vd experiment id của MLflow); rỗng = không header."""
    assert tracing.parse_headers("") is None
    assert tracing.parse_headers("x-mlflow-experiment-id=7, a = b") == {"x-mlflow-experiment-id": "7", "a": "b"}
    with pytest.raises(ValueError):
        tracing.parse_headers("x-mlflow-experiment-id")
