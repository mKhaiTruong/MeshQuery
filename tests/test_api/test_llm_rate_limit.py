"""Integration test HTTP cho trần gọi LLM/ngày (LLM10): vượt trần → 429 `rate_limited`, không gọi LLM.

Chạy thật: route + TicketService + Planner + regenerate, đi đường provider thật (`get_planner_llm` → None).
Thay thế: `get_llm` → LLM giả đếm số lần gọi (không cần OPENAI_API_KEY), `llm_budget` → bộ đếm riêng mỗi test,
connector giả (không Postgres), Settings không đọc .env.
"""

import pytest

from src.api import routes
from src.models.schemas import ReportDecision
from src.services.llm import RATE_LIMITED_MESSAGE
from tests.test_api.test_ticket_gates import ANALYST, APPROVE, MANAGER, QUESTION

# Fixture `api`, `llm`, `set_cap`, `real_llm_env` ở tests/test_api/conftest.py.
pytestmark = pytest.mark.usefixtures("real_llm_env")

REVISE_PLAN = {"action": "revise", "revision": 1, "feedback": "Chỉ lấy kênh tiktok"}
REVISE_REPORT = {"action": "revise", "revision": 1, "feedback": "Trình bày dạng bảng"}
READY_REPORT = {"status": "ready", "presentation": {"detail": "standard", "language": "plain", "layout": "table"}}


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


@pytest.mark.parametrize("length", [2001, 8000])
def test_gate2_long_edited_summary_within_8000_passes_schema(length):
    """Kiểm tra edited_summary dài 2001 / 8000 ký tự hợp lệ ở schema: trần là 8000, không phải 2000 cũ.

    Không đi qua publish: lời tự do không khớp số evidence sẽ bị grounding chặn (test ở test_ticket_service).
    """
    decision = ReportDecision(action="approve", revision=1, edited_summary="x" * length)

    assert len(decision.edited_summary) == length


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


# ----- #120: [Đúng] (confirm=true) không gọi LLM → không bị trần LLM/ngày chặn -----

PROPOSAL_QUESTION = "Tổng chi phí quảng cáo tháng 11/2026, email với tiktok thì khỏi tính"
PROPOSAL_ANALYSIS = {
    "status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
    "filters": {"period_start": "2026-11-01", "period_end": "2026-12-01", "channels": None,
                "exclude_channels": ["email", "tiktok"]},
    "suggestions": [],
}
CONFIRM_BODY = {"confirm": True}


def _seed_proposal_ticket():
    """Tạo sẵn ticket có proposal của mgr_01 trong store RAM của route (LLM giả theo kịch bản, ngoài HTTP)."""
    import asyncio
    import json
    from types import SimpleNamespace

    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    from src.models.schemas import TicketCreate
    from src.services.ticket_service import LlmPlanner, TicketService

    replies = iter([PROPOSAL_ANALYSIS, {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"}])
    planner = LlmPlanner(RunnableLambda(lambda _: AIMessage(content=json.dumps(next(replies)))))
    manager = SimpleNamespace(user_id="mgr_01", role="manager", domains=frozenset())
    record = asyncio.run(TicketService(routes._TICKETS, planner).create(TicketCreate(question=PROPOSAL_QUESTION), manager))
    assert record.error.proposal is not None and record.pending_plan is not None
    return record.ticket.ticket_id, record.error.proposal.interpretation


def test_confirm_over_cap_still_works_without_llm_call(api, llm, set_cap):
    """Kiểm tra hết LLM_DAILY_CAP vẫn [Đúng] được (không 429): không gọi LLM, ticket vào Gate 1, view không lộ pending."""
    ticket_id, interpretation = _seed_proposal_ticket()
    set_cap(0)

    resp = api.post(_url(ticket_id, "/clarification"), json=CONFIRM_BODY, headers=MANAGER)

    assert resp.status_code == 200, resp.json()
    view = resp.json()
    assert (view["ticket"]["status"], view["error"], view["plan"]) == ("awaiting_plan_approval", None, None)
    assert view["clarifications"] == [f"Xác nhận: {interpretation}"]
    assert "pending" not in resp.text
    assert llm.calls == []


def test_analyst_sees_confirmed_plan(api, llm, set_cap):
    """Kiểm tra sau [Đúng], Analyst GET /plan thấy đúng plan đề xuất (loại email + tiktok, query_metric)."""
    ticket_id, _ = _seed_proposal_ticket()
    api.post(_url(ticket_id, "/clarification"), json=CONFIRM_BODY, headers=MANAGER)

    resp = api.get(_url(ticket_id, "/plan"), headers=ANALYST)

    assert resp.status_code == 200, resp.json()
    plan = resp.json()
    assert (plan["metrics"][-1:], plan["operations"][-1]["op"]) == (["ad_spend"], "query_metric")
    assert (plan["params"]["channels"], plan["params"]["exclude_channels"]) == (None, ["email", "tiktok"])


def test_confirm_without_proposal_returns_409(api, llm, set_cap):
    """Kiểm tra [Đúng] khi ticket chỉ có chip → 409 conflict, ticket + clarifications không đổi, không gọi LLM thêm."""
    set_cap(10)
    created = api.post("/api/v1/tickets", json={"question": "Campaign nào ROAS lệch?"}, headers=MANAGER).json()
    ticket_id = created["ticket"]["ticket_id"]
    assert created["error"]["proposal"] is None

    resp = api.post(_url(ticket_id, "/clarification"), json=CONFIRM_BODY, headers=MANAGER)

    assert resp.status_code == 409
    assert resp.json() == {"code": "conflict", "message": "Không có đề xuất để xác nhận"}
    view = api.get(_url(ticket_id), headers=MANAGER).json()
    assert (view["ticket"]["status"], view["clarifications"]) == ("needs_clarification", [])
    assert llm.calls == ["planner"]


def test_confirm_with_choice_returns_422(api, llm, set_cap):
    """Kiểm tra body confirm=true kèm choice → 422 Pydantic, không gọi LLM, ticket giữ nguyên."""
    ticket_id, _ = _seed_proposal_ticket()

    resp = api.post(_url(ticket_id, "/clarification"), json={"confirm": True, "choice": "Đúng"}, headers=MANAGER)

    assert resp.status_code == 422
    assert llm.calls == []
    assert api.get(_url(ticket_id), headers=MANAGER).json()["ticket"]["status"] == "needs_clarification"
