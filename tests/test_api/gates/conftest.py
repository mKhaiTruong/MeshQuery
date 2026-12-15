"""Fixture cho test HTTP 2 cổng duyệt: Settings không đọc .env, store RAM sạch, Planner stub, connector giả."""


import pytest
from fastapi.testclient import TestClient

from src.api import routes
from src.config import Settings, get_settings
from src.main import app
from src.services.llm import stub_planner_llm
from tests.test_api.http_support import FakeConnector


@pytest.fixture
def api():
    return TestClient(app)


@pytest.fixture
def settings():
    """Settings không đọc .env; test đổi field được (vd planner_llm)."""
    value = Settings(_env_file=None)
    app.dependency_overrides[get_settings] = lambda: value
    return value


@pytest.fixture(autouse=True)
def _isolate(settings):
    routes._TICKETS.clear()
    routes._TICKET_LOCKS.clear()
    app.dependency_overrides[routes.get_planner_llm] = stub_planner_llm
    yield
    routes._TICKETS.clear()
    app.dependency_overrides.clear()


@pytest.fixture
def connector():
    fake = FakeConnector()
    app.dependency_overrides[routes.get_connector] = lambda: fake
    return fake
