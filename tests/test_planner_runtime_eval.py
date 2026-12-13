import json
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from eval.planner_runtime import assert_runtime_compatible, run_runtime_case, runtime_snapshot
from src.agents import planner
from src.agents.agentic_rag import planner_context
from src.agents.example_retriever import load_examples
from src.api import routes
from src.main import app


@pytest.mark.parametrize("rag", ["0", "1"])
async def test_evaluator_payload_and_retrieval_match_runtime(monkeypatch, rag):
    monkeypatch.setenv("PLANNER_RAG_ENABLED", rag)
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", rag)
    # Loading the real knowledge files can exceed the production deadline on CI.
    # This test compares payloads. The retrieval tests cover the timeout fallback.
    monkeypatch.setattr(planner_context, "RETRIEVAL_TIMEOUT_SECONDS", 10.0)
    captured = []
    settings = routes.get_settings()
    monkeypatch.setattr(settings, "planner_llm", "openai")
    example = load_examples()[0]

    class FixedExamples:
        async def search(self, question, **kwargs):
            return [example]

    def answer(messages, **bound):
        captured.append(([message.content for message in messages], bound))
        payload = {"status": "unsupported"}
        return AIMessage(content=json.dumps(payload))

    monkeypatch.setattr(planner, "_default_retriever", lambda: FixedExamples())
    monkeypatch.setattr(planner, "get_llm", lambda task, **kwargs: RunnableLambda(answer))
    monkeypatch.setattr(planner.llm_budget, "consume", lambda: None)
    question = "Tổng doanh thu của tháng 10/2026"
    full_request = {"question": question, "grain": "month", "period_hint": None, "priority": "normal"}
    store = routes.InMemoryTicketRepository()
    with patch.dict(app.dependency_overrides, {routes.get_ticket_repository: lambda: store}):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://runtime") as client:
            api = await client.post("/api/v1/tickets", json=full_request, headers={"x-role": "manager", "x-user": "mgr_01"})
    evaluation = await run_runtime_case({"question": question})
    assert api.status_code == evaluation["http_status"] == 200
    assert api.json()["ticket"]["status"] == evaluation["response"]["ticket"]["status"] == "needs_clarification"
    assert captured[0] == captured[1]
    assert captured[0][1] == {"response_format": {"type": "json_object"}}
    payload = evaluation["calls"][0]["payload"]
    ticket = payload["ticket"] if rag == "1" else payload
    assert ticket == {"question": question, "grain": "month"}
    assert evaluation["knowledge_scope"] == {"role": "manager", "domains": ["marketing", "sales"]}
    assert evaluation["retrieval"]["status"] == ("applied" if rag == "1" else "disabled")
    if rag == "1":
        assert any(document.get("aliases") for document in payload["retrieved_business_context"])


PROPOSAL_QUESTION = "Tổng chi phí quảng cáo tháng 11/2026, email với tiktok thì khỏi tính"
PROPOSAL_ANALYSIS = {
    "status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
    "filters": {"period_start": "2026-11-01", "period_end": "2026-12-01", "channels": None,
                "exclude_channels": ["email", "tiktok"]},
    "suggestions": [],
}


def _proposal_llm():
    replies = iter([PROPOSAL_ANALYSIS, {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"}])
    return RunnableLambda(lambda _: AIMessage(content=json.dumps(next(replies))))


@pytest.fixture
def no_rag(monkeypatch):
    monkeypatch.setenv("PLANNER_RAG_ENABLED", "0")
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "0")


@pytest.mark.usefixtures("no_rag")
async def test_proposal_build_does_not_overwrite_builder_result():
    """Kiểm tra #120: LlmPlanner build 2 lần (gốc + ứng viên) → builder_result vẫn là lần gốc, không phải plan READY.

    Hồi quy: trước đây lần build ứng viên ghi đè builder_result → run_capability_planner đếm nhầm approvable_plan.
    """
    trace = await run_runtime_case({"question": PROPOSAL_QUESTION}, llm=_proposal_llm())

    assert trace["response"]["error"]["proposal"] is not None
    original, proposal = trace["builder_result"], trace["proposal_builder_result"]
    assert (original.status, original.plan) == ("needs_clarification", None)
    assert proposal.status == "ready" and proposal.plan is not None
    assert "builder_ms" in trace and "proposal_builder_ms" in trace
    assert (trace["errors"], trace["proposal_errors"]) == ([], [])


@pytest.mark.usefixtures("no_rag")
async def test_proposal_build_error_goes_to_proposal_errors(monkeypatch):
    """Kiểm tra lỗi khi build ứng viên (service đã bắt, giữ câu hỏi lại cũ) không bị tính là lỗi của ticket."""
    from src.agents.plan_builder import PlanBuildError
    from src.services import ticket_adapters

    real_build = ticket_adapters.build_query_plan

    def failing_candidate_build(analysis, **kwargs):
        if analysis.status == "ready":
            raise PlanBuildError("invalid_plan_metrics")
        return real_build(analysis, **kwargs)

    monkeypatch.setattr(ticket_adapters, "build_query_plan", failing_candidate_build)
    trace = await run_runtime_case({"question": PROPOSAL_QUESTION}, llm=_proposal_llm())

    assert trace["http_status"] == 200
    assert trace["response"]["error"]["proposal"] is None
    assert trace["errors"] == [] and trace["builder_result"].status == "needs_clarification"
    assert [type(exc).__name__ for exc in trace["proposal_errors"]] == ["PlanBuildError"]
    assert trace["proposal_builder_result"] is None


def test_snapshot_detects_environment_and_payload_drift(monkeypatch):
    monkeypatch.setenv("PLANNER_RAG_ENABLED", "1")
    runtime = runtime_snapshot()
    assert_runtime_compatible(runtime, runtime_snapshot())
    monkeypatch.setenv("PLANNER_RAG_ENABLED", "0")
    with pytest.raises(ValueError, match="configuration drift: flags, retrieval"):
        assert_runtime_compatible(runtime, runtime_snapshot())
    changed_payload = {**runtime, "input_defaults": {**runtime["input_defaults"], "grain": None}}
    with pytest.raises(ValueError, match="configuration drift: input_defaults"):
        assert_runtime_compatible(runtime, changed_payload)
