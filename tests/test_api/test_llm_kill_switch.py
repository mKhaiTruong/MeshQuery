"""Cầu dao tổng `llm_kill_switch` (catalog/flags.yaml): bật → 503 `llm_disabled`, 0 lời gọi LLM, dữ liệu không đổi."""

import pytest

from src.api import routes
from src.flags import snapshot
from src.services.llm import LLM_DISABLED_MESSAGE, LLMKillSwitchError, llm_budget
from tests.test_api.test_ticket_gates import ANALYST, MANAGER, QUESTION

pytestmark = pytest.mark.usefixtures("real_llm_env")

REVISE_PLAN = {"action": "revise", "revision": 1, "feedback": "Chỉ lấy kênh tiktok"}


def _assert_disabled(resp):
    assert resp.status_code == 503
    assert resp.json() == {"code": "llm_disabled", "message": LLM_DISABLED_MESSAGE}


def test_kill_switch_blocks_budget_before_counting(monkeypatch):
    monkeypatch.setenv("LLM_KILL_SWITCH", "1")
    llm_budget.reset()
    with pytest.raises(LLMKillSwitchError):
        llm_budget.consume()
    assert llm_budget.used == 0


def test_create_ticket_with_kill_switch_returns_503_without_llm_call(api, llm, set_cap, monkeypatch):
    set_cap(10)
    monkeypatch.setenv("LLM_KILL_SWITCH", "1")

    resp = api.post("/api/v1/tickets", json={"question": QUESTION}, headers=MANAGER)

    _assert_disabled(resp)
    assert llm.calls == []
    assert routes._TICKETS == {}


def test_existing_ticket_stays_readable_and_revise_is_503(api, llm, set_cap, monkeypatch):
    set_cap(10)
    created = api.post("/api/v1/tickets", json={"question": QUESTION}, headers=MANAGER)
    ticket_id = created.json()["ticket"]["ticket_id"]
    monkeypatch.setenv("LLM_KILL_SWITCH", "on")

    _assert_disabled(api.post(f"/api/v1/tickets/{ticket_id}/plan/decision", json=REVISE_PLAN, headers=ANALYST))
    view = api.get(f"/api/v1/tickets/{ticket_id}", headers=ANALYST)
    assert view.status_code == 200
    assert (view.json()["ticket"]["status"], view.json()["plan"]["revision"]) == ("awaiting_plan_approval", 1)
    assert llm.calls == ["planner"]


def test_flags_endpoint_shows_effective_values(api, monkeypatch):
    monkeypatch.setenv("LLM_KILL_SWITCH", "1")
    body = api.get("/api/v1/monitor/flags", headers=ANALYST).json()
    assert body == snapshot()  # conftest tắt junk gate → endpoint phải phản ánh giá trị THẬT, không phải default
    assert body["llm_kill_switch"] is True
