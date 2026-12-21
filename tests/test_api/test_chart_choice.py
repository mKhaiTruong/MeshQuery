"""HTTP wiring and visibility of optional chart choice, with fake Planner/DB/provider."""

import pytest
from fastapi.testclient import TestClient

from src.api import routes
from src.config import Settings, get_settings
from src.main import app
from src.services import chart_selection
from src.services.llm import LLMDailyBudget, stub_planner_llm
from tests.test_api.http_support import ANALYST, ANALYST_MKT, APPROVE, MANAGER, QUESTION, FakeConnector
from tests.test_services.test_chart_selection import FakeChartLLM


@pytest.fixture
def setup_chart_api(monkeypatch):
    monkeypatch.setenv("DASHBOARD_LLM", "1")
    settings = Settings(_env_file=None, planner_llm="openai")
    llm = FakeChartLLM({"chart_id": "roas:kpi", "intent": "single_value"})
    budget = LLMDailyBudget(cap=10)
    monkeypatch.setattr(chart_selection, "llm_budget", budget)
    monkeypatch.setattr(chart_selection, "get_llm", lambda *a, **k: llm)
    routes._TICKETS.clear()
    routes._TICKET_LOCKS.clear()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[routes.get_planner_llm] = stub_planner_llm
    app.dependency_overrides[routes.get_connector] = FakeConnector
    yield TestClient(app), settings, llm, budget
    app.dependency_overrides.clear()
    routes._TICKETS.clear()


def create(api):
    response = api.post("/api/v1/tickets", json={"question": QUESTION}, headers=MANAGER)
    assert response.status_code == 200
    return f"/api/v1/tickets/{response.json()['ticket']['ticket_id']}"


def test_chart_choice_is_reviewed_and_published_unchanged_over_http(setup_chart_api, monkeypatch):
    api, settings, llm, budget = setup_chart_api
    url = create(api)
    assert llm.calls == []
    assert api.post(url + "/plan/decision", json=APPROVE, headers=ANALYST_MKT).status_code == 403
    assert llm.calls == []
    response = api.post(url + "/plan/decision", json=APPROVE, headers=ANALYST)
    assert response.status_code == 200
    choice = response.json()["draft_report"]["chart_choice"]
    assert choice == {"id": "roas:kpi", "kind": "kpi", "intent": "single_value", "source": "llm"}
    assert api.get(url, headers=MANAGER).json()["draft_report"] is None
    assert api.post(url + "/report/decision", json=APPROVE, headers=ANALYST_MKT).status_code == 403
    monkeypatch.setenv("DASHBOARD_LLM", "0")
    response = api.post(url + "/report/decision", json=APPROVE, headers=ANALYST)
    assert response.status_code == 200
    assert response.json()["published_report"]["chart_choice"] == choice
    assert api.get(url, headers=MANAGER).json()["published_report"]["chart_choice"] == choice
    assert len(llm.calls) == budget.used == 1


@pytest.mark.parametrize("disabled,stub", [(True, False), (False, True)])
def test_feature_disabled_or_mock_preserves_old_behavior(setup_chart_api, monkeypatch, disabled, stub):
    api, settings, llm, budget = setup_chart_api
    monkeypatch.setenv("DASHBOARD_LLM", "0" if disabled else "1")
    settings.planner_llm = "stub" if stub else "openai"
    response = api.post(create(api) + "/plan/decision", json=APPROVE, headers=ANALYST)
    assert response.status_code == 200
    assert response.json()["draft_report"]["chart_choice"] is None
    assert len(llm.calls) == budget.used == 0


def test_chart_quota_exhaustion_returns_a_draft_with_fallback_not_429(setup_chart_api, monkeypatch):
    api, settings, llm, budget = setup_chart_api
    monkeypatch.setattr(chart_selection, "llm_budget", LLMDailyBudget(cap=0))
    response = api.post(create(api) + "/plan/decision", json=APPROVE, headers=ANALYST)
    assert response.status_code == 200
    assert response.json()["ticket"]["status"] == "awaiting_report_review"
    assert response.json()["draft_report"]["chart_choice"]["source"] == "fallback"
    assert llm.calls == []
