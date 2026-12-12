import json
import logging
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from src.agents.agentic_rag import load_knowledge_base
from src.agents.agentic_rag.planner_context import LexicalKnowledgeRetriever
from src.api import routes
from src.config import Settings, get_settings
from src.main import app
from src.services.llm import stub_planner_llm
from src.services.ticket_service import InMemoryTicketRepository

QUESTION = "Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"
HEADERS = {"X-Role": "manager", "X-User": "mgr_01"}
LOGGER = "src.agents.agentic_rag.planner_context"


@pytest.mark.parametrize(
    ("enabled", "domains", "fail", "expected"),
    [
        ("0", {"marketing"}, False, None),
        ("1", {"marketing"}, False, "applied"),
        ("1", None, False, "applied"),
        ("1", set(), False, "scope_unavailable"),
        ("1", {"marketing", "unknown"}, False, "scope_unavailable"),
        ("1", {"marketing"}, True, "error"),
    ],
)
def test_ticket_create_passes_only_authorized_context(monkeypatch, caplog, enabled, domains, fail, expected):
    monkeypatch.setenv("PLANNER_RAG_ENABLED", enabled)
    caplog.set_level(logging.INFO, logger=LOGGER)
    viewer = routes.MOCK_USERS["mgr_01"]
    assert viewer.domains == frozenset()
    if domains is not None:
        monkeypatch.setitem(routes.MOCK_USERS, viewer.user_id, replace(
            viewer, domains=routes.MOCK_USERS["ana_mkt"].domains, knowledge_domains=frozenset(domains),
        ))
    else:
        domains = {"marketing", "sales"}
    repository = InMemoryTicketRepository()
    classifier = stub_planner_llm()
    payloads = []
    scopes = []
    original_retrieve = LexicalKnowledgeRetriever.retrieve

    async def retrieve(self, question, scope):
        scopes.append(scope)
        if fail:
            raise RuntimeError("test retrieval failure")
        return await original_retrieve(self, question, scope)

    async def classify(messages):
        payloads.append(json.loads(messages[-1].content))
        return await classifier.ainvoke(messages)

    monkeypatch.setattr(LexicalKnowledgeRetriever, "retrieve", retrieve)
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: Settings(_env_file=None))
    monkeypatch.setitem(app.dependency_overrides, routes.get_ticket_repository, lambda: repository)
    monkeypatch.setitem(app.dependency_overrides, routes.get_planner_llm, lambda: RunnableLambda(classify))
    response = TestClient(app).post("/api/v1/tickets", headers=HEADERS, json={"question": QUESTION})

    assert response.status_code == 200
    assert response.json()["ticket"]["status"] == "awaiting_plan_approval"
    assert len(payloads) == 1
    traces = [
        json.loads(record.getMessage().split(" ", 1)[1]) for record in caplog.records if record.name == LOGGER
    ]
    if expected == "applied":
        scope, = scopes
        assert scope.role == viewer.role and scope.domains == domains
        trace, = traces
        assert trace["status"] == "applied"
        payload, = payloads
        assert payload["ticket"]["question"] == QUESTION
        ids = [entry["document_id"] for entry in payload["retrieved_business_context"]]
        assert ids and ids == trace["selected_document_ids"]
        approved = load_knowledge_base().documents_for_indexing(role=scope.role, allowed_domains=scope.domains)
        assert set(ids) <= {doc.document_id for doc in approved}
    else:
        assert payloads[0]["question"] == QUESTION
        assert "retrieved_business_context" not in payloads[0]
        assert [trace["fallback_reason"] for trace in traces] == ([expected] if expected else [])
        assert len(scopes) == int(fail)


def test_invalid_role_cannot_create_ticket(monkeypatch):
    monkeypatch.setenv("PLANNER_RAG_ENABLED", "1")
    response = TestClient(app).post(
        "/api/v1/tickets", headers=HEADERS | {"X-Role": "unknown"}, json={"question": QUESTION},
    )
    assert response.status_code == 401


def test_semantic_metric_match_does_not_grant_analyst_domain_access(monkeypatch):
    repository = InMemoryTicketRepository()
    phrase = "Số tiền bán hàng đã khớp sổ"
    responses = iter([
        {"status": "ready", "intent": "query_metric", "domains": ["sales"], "metrics": ["reconciled_revenue"]},
        {"verdict": "match", "metric": "reconciled_revenue", "quote": phrase},
    ])
    classifier = RunnableLambda(lambda _: AIMessage(content=json.dumps(next(responses))))
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "0")
    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: Settings(_env_file=None))
    monkeypatch.setitem(app.dependency_overrides, routes.get_ticket_repository, lambda: repository)
    monkeypatch.setitem(app.dependency_overrides, routes.get_planner_llm, lambda: classifier)
    client = TestClient(app)
    created = client.post("/api/v1/tickets", headers=HEADERS, json={"question": f"{phrase} tháng 10/2026?"})
    assert created.status_code == 200
    ticket = created.json()["ticket"]
    assert ticket["status"] == "awaiting_plan_approval"
    response = client.get(
        f"/api/v1/tickets/{ticket['ticket_id']}/plan",
        headers={"X-Role": "analyst", "X-User": "ana_mkt"},
    )
    assert response.status_code == 403
    assert response.json()["denied_domains"] == ["sales"]


def test_clarification_uses_current_viewer_permissions(monkeypatch):
    monkeypatch.setenv("PLANNER_RAG_ENABLED", "1")
    viewer = routes.MOCK_USERS["mgr_01"]
    monkeypatch.setitem(
        routes.MOCK_USERS, viewer.user_id, replace(viewer, knowledge_domains=routes.MOCK_USERS["ana_mkt"].domains),
    )
    repository = InMemoryTicketRepository()
    payloads = []
    choice = "Kỳ chính: tháng 10/2026"

    def classify(messages):
        payloads.append(json.loads(messages[-1].content))
        return AIMessage(content=json.dumps({"status": "needs_clarification", "suggestions": [choice]}))

    monkeypatch.setitem(app.dependency_overrides, get_settings, lambda: Settings(_env_file=None))
    monkeypatch.setitem(app.dependency_overrides, routes.get_ticket_repository, lambda: repository)
    monkeypatch.setitem(app.dependency_overrides, routes.get_planner_llm, lambda: RunnableLambda(classify))
    client = TestClient(app)
    created = client.post("/api/v1/tickets", headers=HEADERS, json={"question": "Cho biết Reported ROAS"})
    assert created.status_code == 200
    ticket = created.json()["ticket"]
    assert ticket["status"] == "needs_clarification"
    assert payloads[0]["retrieved_business_context"]

    monkeypatch.setitem(routes.MOCK_USERS, viewer.user_id, replace(viewer, knowledge_domains=frozenset()))
    clarified = client.post(
        f"/api/v1/tickets/{ticket['ticket_id']}/clarification", headers=HEADERS, json={"choice": choice},
    )
    assert clarified.status_code == 200
    assert payloads[-1]["question"].endswith(choice)
    assert "retrieved_business_context" not in payloads[-1]
