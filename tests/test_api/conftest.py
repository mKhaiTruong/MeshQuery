"""Fixture dùng chung cho test API đi đường LLM thật nhưng thay bằng LLM giả (không gọi OpenAI).

Dùng: `pytestmark = pytest.mark.usefixtures("real_llm_env")` ở module cần, rồi xin `api`, `llm`, `set_cap`.
`real_llm_env` KHÔNG autouse: test_routes / test_ticket_gates có `_isolate` riêng dùng stub Planner.
"""

import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from src.api import routes
from src.config import Settings, get_settings
from src.main import app
from src.services.llm import LLMDailyBudget, stub_planner_llm
from tests.test_api.http_support import FakeConnector


class FakeLLM:
    """LLM giả: tạo ticket → JSON của stub; revise plan / tạo lại report → lần lượt các reply cho sẵn.

    `calls` ghi loại mỗi lần bị gọi ("planner" | "revise" | "report") để assert LLM có bị gọi hay không.
    """

    def __init__(self, report_replies=(), revise_replies=()):
        self.report_replies = list(report_replies)
        self.revise_replies = list(revise_replies)
        self.calls: list[str] = []
        self._stub = stub_planner_llm()

    def bind(self, **_kwargs):
        return self

    async def ainvoke(self, messages):
        content = messages[-1].content
        if "current_summary" in content:
            self.calls.append("report")
            reply = self.report_replies.pop(0)
        elif "analyst_feedback" in content:
            self.calls.append("revise")
            reply = self.revise_replies.pop(0)
        else:
            self.calls.append("planner")
            return self._stub.invoke(messages)
        return AIMessage(content=reply if isinstance(reply, str) else json.dumps(reply))


@pytest.fixture
def api():
    return TestClient(app)


@pytest.fixture(autouse=True)
def _ram_ticket_store():
    """Test API luôn dùng store RAM `routes._TICKETS`, kể cả khi `.env` có TICKET_DB_URL (không ghi DB thật)."""
    app.dependency_overrides[routes.get_ticket_repository] = lambda: routes._TICKETS
    yield
    app.dependency_overrides.pop(routes.get_ticket_repository, None)


@pytest.fixture
def real_llm_env():
    """Đi đường LLM thật (get_planner_llm → None) với Settings sạch + connector giả."""
    settings = Settings(_env_file=None)
    routes._TICKETS.clear()
    routes._TICKET_LOCKS.clear()
    routes._IDEMPOTENCY.clear()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[routes.get_planner_llm] = lambda: None
    app.dependency_overrides[routes.get_connector] = FakeConnector
    yield
    routes._TICKETS.clear()
    app.dependency_overrides.clear()


@pytest.fixture
def llm(monkeypatch):
    fake = FakeLLM()
    monkeypatch.setattr("src.agents.planner.get_llm", lambda *a, **k: fake)
    monkeypatch.setattr("src.services.report_regeneration.get_llm", lambda *a, **k: fake)
    return fake


@pytest.fixture
def set_cap(monkeypatch):
    """Thay bộ đếm toàn cục bằng bộ đếm mới có trần `cap` (gọi lại được giữa test)."""

    def _set(cap: int) -> LLMDailyBudget:
        budget = LLMDailyBudget(cap)
        monkeypatch.setattr("src.agents.planner.llm_budget", budget)
        monkeypatch.setattr("src.services.report_regeneration.llm_budget", budget)
        return budget

    return _set
