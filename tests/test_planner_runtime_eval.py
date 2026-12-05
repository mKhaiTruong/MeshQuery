import json
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from eval.planner_runtime import assert_runtime_compatible, run_runtime_case, runtime_snapshot
from src.agents import planner
from src.agents.example_retriever import load_examples
from src.api import routes
from src.main import app


@pytest.mark.parametrize("rag", ["0", "1"])
async def test_evaluator_payload_and_retrieval_match_runtime(monkeypatch, rag):
    monkeypatch.setenv("PLANNER_RAG_ENABLED", rag)
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", rag)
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
