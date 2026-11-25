"""Integration test HTTP cho trần gọi LLM/ngày (LLM10): vượt trần → 429 `rate_limited`, không gọi LLM.

Chạy thật: route + TicketService + Planner + regenerate, đi đường provider thật (`get_planner_llm` → None).
Thay thế: `get_llm` → LLM giả đếm số lần gọi (không cần OPENAI_API_KEY), `llm_budget` → bộ đếm riêng mỗi test,
connector giả (không Postgres), Settings không đọc .env.
"""

import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage

from src.api import routes
from src.config import Settings, get_settings
from src.main import app
from src.services.llm import RATE_LIMITED_MESSAGE, LLMDailyBudget, stub_planner_llm
from tests.test_api.test_ticket_gates import ANALYST, APPROVE, MANAGER, QUESTION, FakeConnector

REVISE_PLAN = {"action": "revise", "revision": 1, "feedback": "Chỉ lấy kênh tiktok"}
REVISE_REPORT = {"action": "revise", "revision": 1, "feedback": "Trình bày dạng bảng"}
READY_REPORT = {"status": "ready", "presentation": {"detail": "standard", "language": "plain", "layout": "table"}}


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
def _isolate():
    """Đi đường LLM thật (get_planner_llm → None) với Settings sạch + connector giả."""
    settings = Settings(_env_file=None)
    routes._TICKETS.clear()
    routes._TICKET_LOCKS.clear()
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


def _assert_rate_limited(resp):
    assert resp.status_code == 429
    assert resp.json() == {"code": "rate_limited", "message": RATE_LIMITED_MESSAGE}


def _url(ticket_id, path=""):
    return f"/api/v1/tickets/{ticket_id}{path}"


def _create(api):
    resp = api.post("/api/v1/tickets", json={"question": QUESTION}, headers=MANAGER)
    assert resp.status_code == 200
    return resp.json()["ticket"]["ticket_id"]


# ----- Planner: POST /tickets -----


def test_create_ticket_over_cap_returns_429_without_llm_call(api, llm, set_cap):
    """Kiểm tra chạm trần → 429 rate_limited + message tiếng Việt, LLM không bị gọi, không lưu ticket."""
    set_cap(0)

    resp = api.post("/api/v1/tickets", json={"question": QUESTION}, headers=MANAGER)

    _assert_rate_limited(resp)
    assert llm.calls == []
    assert routes._TICKETS == {}


def test_cap_is_global_across_users(api, llm, set_cap):
    """Kiểm tra trần dùng chung toàn app (giới hạn đã biết): Manager dùng hết lượt → Analyst revise bị 429."""
    set_cap(1)
    ticket_id = _create(api)  # mgr_01 dùng lượt duy nhất

    other = api.post(_url(ticket_id, "/plan/decision"), json=REVISE_PLAN, headers=ANALYST)  # ana_all

    _assert_rate_limited(other)
    assert llm.calls == ["planner"]


# ----- Gate 1 revise -----


def test_gate1_revise_over_cap_returns_429_and_keeps_plan(api, llm, set_cap):
    """Kiểm tra revise plan khi hết lượt → 429, LLM không bị gọi, plan revision 1 giữ nguyên."""
    set_cap(10)
    ticket_id = _create(api)
    set_cap(0)

    resp = api.post(_url(ticket_id, "/plan/decision"), json=REVISE_PLAN, headers=ANALYST)

    _assert_rate_limited(resp)
    assert "revise" not in llm.calls
    view = api.get(_url(ticket_id), headers=ANALYST).json()
    assert (view["ticket"]["status"], view["plan"]["revision"]) == ("awaiting_plan_approval", 1)


# ----- Gate 2 regenerate -----


def _at_gate2(api, set_cap):
    set_cap(10)
    ticket_id = _create(api)
    resp = api.post(_url(ticket_id, "/plan/decision"), json=APPROVE, headers=ANALYST)
    assert resp.json()["ticket"]["status"] == "awaiting_report_review"
    return ticket_id


def test_gate2_regenerate_over_cap_returns_429_and_keeps_draft(api, llm, set_cap):
    """Kiểm tra tạo lại report khi hết lượt → 429, LLM không bị gọi, draft revision 1 giữ nguyên."""
    ticket_id = _at_gate2(api, set_cap)
    llm.report_replies = [READY_REPORT]
    set_cap(0)

    resp = api.post(_url(ticket_id, "/report/decision"), json=REVISE_REPORT, headers=ANALYST)

    _assert_rate_limited(resp)
    assert "report" not in llm.calls
    view = api.get(_url(ticket_id), headers=ANALYST).json()
    assert (view["ticket"]["status"], view["draft_report"]["revision"]) == ("awaiting_report_review", 1)


def test_gate2_regenerate_retry_over_cap_returns_429(api, llm, set_cap):
    """Kiểm tra nhánh retry: còn 1 lượt, LLM trả JSON sai → retry bị chặn → vẫn 429 (không phải 502)."""
    ticket_id = _at_gate2(api, set_cap)
    llm.report_replies = ["not json", READY_REPORT]
    set_cap(1)

    resp = api.post(_url(ticket_id, "/report/decision"), json=REVISE_REPORT, headers=ANALYST)

    _assert_rate_limited(resp)
    assert llm.calls.count("report") == 1
    view = api.get(_url(ticket_id), headers=ANALYST).json()
    assert view["draft_report"]["revision"] == 1


def test_gate2_regenerate_within_cap_still_works(api, llm, set_cap):
    """Kiểm tra còn lượt thì hành vi cũ giữ nguyên: tạo lại draft revision 2."""
    ticket_id = _at_gate2(api, set_cap)
    llm.report_replies = [READY_REPORT]

    resp = api.post(_url(ticket_id, "/report/decision"), json=REVISE_REPORT, headers=ANALYST)

    assert resp.status_code == 200
    assert resp.json()["draft_report"]["revision"] == 2


# ----- LLM10 phía input: giới hạn độ dài text Analyst gửi -----

TOO_LONG = "x" * 2001
SUMMARY_TOO_LONG = "x" * 8001  # edited_summary không vào LLM → trần riêng 8000


@pytest.mark.parametrize("action", ["revise", "reject"])
def test_gate1_feedback_over_2000_chars_returns_422_without_llm_call(api, llm, set_cap, action):
    """Kiểm tra feedback Gate 1 dài 2001 ký tự → 422 (Pydantic), LLM không bị gọi, plan giữ nguyên."""
    set_cap(10)
    ticket_id = _create(api)

    resp = api.post(
        _url(ticket_id, "/plan/decision"), json={"action": action, "revision": 1, "feedback": TOO_LONG}, headers=ANALYST,
    )

    assert resp.status_code == 422
    assert "detail" in resp.json()
    assert llm.calls == ["planner"]
    view = api.get(_url(ticket_id), headers=ANALYST).json()
    assert (view["ticket"]["status"], view["plan"]["revision"]) == ("awaiting_plan_approval", 1)


def test_gate1_feedback_exactly_2000_chars_is_accepted(api, llm, set_cap):
    """Kiểm tra biên trên: feedback đúng 2000 ký tự vẫn qua schema (reject → 200)."""
    set_cap(10)
    ticket_id = _create(api)

    resp = api.post(
        _url(ticket_id, "/plan/decision"), json={"action": "reject", "revision": 1, "feedback": "x" * 2000},
        headers=ANALYST,
    )

    assert resp.status_code == 200
    assert resp.json()["ticket"]["status"] == "rejected"


@pytest.mark.parametrize(
    "body",
    [
        {**REVISE_REPORT, "feedback": TOO_LONG},
        {"action": "approve", "revision": 1, "edited_summary": SUMMARY_TOO_LONG},
    ],
    ids=["feedback", "edited_summary"],
)
def test_gate2_text_over_limit_returns_422_without_llm_call(api, llm, set_cap, body):
    """Kiểm tra Gate 2 feedback > 2000 / edited_summary > 8000 ký tự → 422, không gọi LLM, draft giữ nguyên."""
    ticket_id = _at_gate2(api, set_cap)

    resp = api.post(_url(ticket_id, "/report/decision"), json=body, headers=ANALYST)

    assert resp.status_code == 422
    assert "report" not in llm.calls
    view = api.get(_url(ticket_id), headers=ANALYST).json()
    assert (view["ticket"]["status"], view["draft_report"]["revision"]) == ("awaiting_report_review", 1)


def test_gate2_long_edited_summary_within_8000_is_published(api, llm, set_cap):
    """Kiểm tra draft dài (vd 2001 và 8000 ký tự) vẫn publish được: không bị 422 như trần 2000 cũ."""
    for length in (2001, 8000):
        ticket_id = _at_gate2(api, set_cap)
        resp = api.post(
            _url(ticket_id, "/report/decision"),
            json={"action": "approve", "revision": 1, "edited_summary": "x" * length},
            headers=ANALYST,
        )

        assert resp.status_code == 200
        assert resp.json()["ticket"]["status"] == "published"


def test_clarification_choice_over_2000_chars_returns_422(api, llm, set_cap):
    """Kiểm tra choice dài 2001 ký tự → 422 Pydantic (body {detail}), không chạy lại Planner, ticket giữ nguyên."""
    set_cap(10)
    resp = api.post("/api/v1/tickets", json={"question": "Campaign nào ROAS lệch?"}, headers=MANAGER)
    ticket_id = resp.json()["ticket"]["ticket_id"]
    assert resp.json()["ticket"]["status"] == "needs_clarification"

    bad = api.post(_url(ticket_id, "/clarification"), json={"choice": TOO_LONG}, headers=MANAGER)

    assert bad.status_code == 422
    assert "detail" in bad.json()
    assert llm.calls == ["planner"]
    assert api.get(_url(ticket_id), headers=MANAGER).json()["ticket"]["status"] == "needs_clarification"
