import json
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from pydantic import ValidationError

from src.api import routes
from src.config import get_settings
from src.main import app
from src.models.schemas import (
    ClarificationAnswer,
    DomainResult,
    DraftReport,
    Error,
    EvidenceBundle,
    PlanDecision,
    PublishedReport,
    QueryPlan,
    ReportDecision,
    Ticket,
    TicketCreate,
    TicketView,
)
from src.services.llm import stub_planner_llm

MANAGER = {"X-Role": "manager", "X-User": "mgr_01"}
MANAGER_2 = {"X-Role": "manager", "X-User": "mgr_02"}
ANALYST = {"X-Role": "analyst", "X-User": "ana_all"}
ANALYST_MKT = {"X-Role": "analyst", "X-User": "ana_mkt"}

# Planner thật cần năm để giải kỳ ("Tháng 10" thiếu năm → needs_clarification).
CLEAR_BODY = {"question": "Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"}
VAGUE_BODY = {"question": "Campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"}


@pytest.fixture
def api():
    """Tạo TestClient đồng bộ cho các endpoint contract MeshQuery."""
    return TestClient(app)


@pytest.fixture(autouse=True)
def _stub_planner_llm():
    """Cho Planner thật (analyze_ticket + build_query_plan) chạy bằng stub LLM: không gọi mạng, kết quả cố định."""
    app.dependency_overrides[routes.get_planner_llm] = stub_planner_llm
    yield
    app.dependency_overrides.pop(routes.get_planner_llm, None)


@pytest.fixture(autouse=True)
def _clear_tickets():
    """Xóa store ticket tạm trước mỗi test để test không phụ thuộc thứ tự chạy."""
    routes._TICKETS.clear()
    yield
    routes._TICKETS.clear()


@pytest.fixture
def second_manager(monkeypatch):
    """Thêm manager `mgr_02` vào MOCK_USERS chỉ trong phạm vi 1 test."""
    monkeypatch.setitem(routes.MOCK_USERS, "mgr_02", routes.MockUser("mgr_02", "manager", frozenset()))


@pytest.mark.asyncio
async def test_health(client):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


@pytest.fixture
def legacy_chat():
    """Bật LEGACY_CHAT_ENABLED cho các test route boilerplate."""
    settings = get_settings().model_copy(update={"legacy_chat_enabled": True})
    app.dependency_overrides[get_settings] = lambda: settings
    yield
    app.dependency_overrides.pop(get_settings, None)


LEGACY_ROUTES = [
    ("post", "/api/v1/chat", {"message": "Chào"}),
    ("post", "/api/v1/chat/resume", {"session_id": "s1", "resume": "approve"}),
    ("get", "/api/v1/status", None),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path", "body"), LEGACY_ROUTES)
async def test_legacy_routes_are_404_by_default(client, monkeypatch, method, path, body):
    monkeypatch.setattr(routes, "agent", None)  # lỡ gọi tới agent thì nổ ngay
    kwargs = {"json": body} if body is not None else {}
    response = await getattr(client, method)(path, **kwargs)
    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}


@pytest.mark.asyncio
async def test_legacy_chat_hidden_even_with_invalid_body(client):
    response = await client.post("/api/v1/chat", json={"message": ""})
    assert response.status_code == 404


def test_legacy_routes_not_in_openapi(api):
    paths = api.get("/openapi.json").json()["paths"]
    assert not {"/api/v1/chat", "/api/v1/chat/resume", "/api/v1/status"} & paths.keys()


@pytest.mark.asyncio
@pytest.mark.usefixtures("legacy_chat")
@pytest.mark.parametrize(("method", "path", "body"), LEGACY_ROUTES[:2])
async def test_legacy_chat_respects_kill_switch(client, monkeypatch, method, path, body):
    monkeypatch.setenv("LLM_KILL_SWITCH", "1")
    monkeypatch.setattr(routes, "agent", None)  # lỡ gọi tới agent (LLM) thì nổ ngay
    response = await getattr(client, method)(path, json=body)
    assert response.status_code == 503
    assert (await client.get("/api/v1/status")).status_code == 200  # không gọi LLM → vẫn chạy


@pytest.mark.asyncio
@pytest.mark.usefixtures("legacy_chat")
async def test_chat_empty_message(client):
    response = await client.post("/api/v1/chat", json={"message": ""})
    assert response.status_code == 422  # Validation error


@pytest.mark.asyncio
@pytest.mark.usefixtures("legacy_chat")
async def test_agent_status(client):
    response = await client.get("/api/v1/status")
    assert response.status_code == 200


@pytest.mark.asyncio
@pytest.mark.usefixtures("legacy_chat")
async def test_chat_without_session_id_gets_own_session(client, monkeypatch):
    from src.models.schemas import AgentDecision
    from tests.conftest import ScriptedReasoner, make_test_graph

    final = AgentDecision(thought="t", action="final", enough_data=True, final_answer="ok")
    monkeypatch.setattr(routes, "agent", make_test_graph(ScriptedReasoner([final, final])))

    first = (await client.post("/api/v1/chat", json={"message": "Chào"})).json()
    second = (await client.post("/api/v1/chat", json={"message": "Chào"})).json()

    assert first["session_id"] and second["session_id"]
    assert first["session_id"] != second["session_id"]


@pytest.mark.asyncio
@pytest.mark.usefixtures("legacy_chat")
async def test_resume_requires_session_id(client):
    response = await client.post("/api/v1/chat/resume", json={"resume": "approve"})
    assert response.status_code == 422


@pytest.mark.asyncio
@pytest.mark.usefixtures("legacy_chat")
async def test_resume_surfaces_second_interrupt(client, monkeypatch):
    from src.models.schemas import AgentDecision
    from tests.conftest import ScriptedReasoner, make_test_graph

    email = AgentDecision(
        thought="gửi", action="tool", tool_name="send_email",
        tool_args={"to": "a@example.com", "subject": "s", "body": "b"},
    )
    monkeypatch.setattr(routes, "agent", make_test_graph(ScriptedReasoner([email, email])))

    first = (await client.post("/api/v1/chat", json={"message": "Gửi 2 email"})).json()
    resumed = await client.post(
        "/api/v1/chat/resume", json={"session_id": first["session_id"], "resume": "approve"}
    )

    assert resumed.status_code == 200
    assert resumed.json()["response"].startswith("[CẦN PHÊ DUYỆT]")


# ---------------------------------------------------------------------------
# Endpoint /tickets (docs/api_contract.md mục 1–2); Planner thật chạy bằng stub LLM
# ---------------------------------------------------------------------------


def _create(api, body=CLEAR_BODY, headers=MANAGER):
    return api.post("/api/v1/tickets", json=body, headers=headers)


def test_create_ticket_with_month_awaits_plan_approval(api):
    """Kiểm tra câu có "tháng" → Planner ra plan, ticket chờ Gate 1, không có error."""
    resp = _create(api)
    assert resp.status_code == 200
    body = resp.json()
    TicketView.model_validate(body)
    assert body["ticket"]["status"] == "awaiting_plan_approval"
    assert body["ticket"]["created_by"] == "mgr_01"
    assert body["ticket"]["question"] == CLEAR_BODY["question"]
    assert body["error"] is None


def test_create_ticket_with_period_hint_awaits_plan_approval(api):
    """Kiểm tra câu không có "tháng" nhưng có period_hint vẫn đi nhánh có plan."""
    resp = _create(api, body={**VAGUE_BODY, "period_hint": "2026-10"})
    assert resp.json()["ticket"]["status"] == "awaiting_plan_approval"


def test_create_vague_ticket_needs_clarification(api):
    """Kiểm tra câu thiếu kỳ → hỏi lại Manager, kèm chip lựa chọn trong error.suggestions."""
    resp = _create(api, body=VAGUE_BODY)
    assert resp.status_code == 200
    body = resp.json()
    assert body["ticket"]["status"] == "needs_clarification"
    assert body["error"]["code"] == "needs_clarification"
    assert body["error"]["suggestions"]


def test_create_then_get_returns_same_ticket(api):
    """Kiểm tra ticket vừa tạo được lưu; Manager GET lại y hệt (không plan), Analyst thấy thêm plan."""
    created = _create(api).json()
    ticket_id = created["ticket"]["ticket_id"]
    assert created["plan"] is None  # response của Manager không lộ plan / SQL

    assert api.get(f"/api/v1/tickets/{ticket_id}", headers=MANAGER).json() == created
    analyst_view = api.get(f"/api/v1/tickets/{ticket_id}", headers=ANALYST).json()
    assert analyst_view["ticket"] == created["ticket"]
    assert analyst_view["plan"]["revision"] == 1


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Role": "manager"},
        {"X-User": "mgr_01"},
        {"X-Role": "admin", "X-User": "mgr_01"},
        {"X-Role": "manager", "X-User": "ghost"},
        {"X-Role": "manager", "X-User": "ana_all"},  # role không khớp user
    ],
)
def test_bad_auth_headers_return_401(api, headers):
    """Kiểm tra thiếu / sai X-Role, X-User → 401 ở cả 3 endpoint."""
    assert _create(api, headers=headers).status_code == 401
    assert api.get("/api/v1/tickets", headers=headers).status_code == 401
    assert api.get("/api/v1/tickets/any", headers=headers).status_code == 401


def test_analyst_cannot_create_ticket(api):
    """Kiểm tra Analyst gọi POST /tickets → 403 (sai role cho endpoint)."""
    assert _create(api, headers=ANALYST).status_code == 403
    assert routes._TICKETS == {}


def test_get_unknown_ticket_returns_404(api):
    """Kiểm tra ticket_id không tồn tại → 404."""
    assert api.get("/api/v1/tickets/nope", headers=ANALYST).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"question": ""},
        {"question": "   "},  # toàn khoảng trắng → PlannerTicket sẽ từ chối, chặn sớm ở API
        {"question": "\n\t"},
        {"question": "x" * 2001},
        {**CLEAR_BODY, "sql": "SELECT 1"},  # extra="forbid"
        {**CLEAR_BODY, "grain": "year"},
        {**CLEAR_BODY, "priority": "urgent"},
        {**CLEAR_BODY, "period_hint": "2026-W43"},  # grain mặc định month
        {**CLEAR_BODY, "grain": "week", "period_hint": "2026-10"},
        {**CLEAR_BODY, "period_hint": "2026-10\n"},  # `$` của re.match khớp trước \n cuối
        {**CLEAR_BODY, "grain": "week", "period_hint": "2026-W43\n"},
        {**CLEAR_BODY, "grain": "week", "period_hint": "2025-W53"},  # 2025 chỉ có 52 tuần ISO
    ],
)
def test_invalid_create_body_returns_422(api, body):
    """Kiểm tra body sai schema TicketCreate → 422, không tạo ticket."""
    assert _create(api, body=body).status_code == 422
    assert routes._TICKETS == {}


def test_list_filters_by_status(api):
    """Kiểm tra ?status= chỉ trả ticket đúng trạng thái; bỏ trống trả tất cả."""
    _create(api)
    _create(api, body=VAGUE_BODY)

    all_views = api.get("/api/v1/tickets", headers=ANALYST).json()
    vague = api.get("/api/v1/tickets?status=needs_clarification", headers=ANALYST).json()
    published = api.get("/api/v1/tickets?status=published", headers=ANALYST).json()

    assert len(all_views) == 2
    assert [v["ticket"]["status"] for v in vague] == ["needs_clarification"]
    assert published == []


def test_list_invalid_status_returns_422(api):
    """Kiểm tra ?status= ngoài enum TicketStatus → 422."""
    assert api.get("/api/v1/tickets?status=done", headers=ANALYST).status_code == 422


def test_list_newest_first_even_with_same_timestamp(api, monkeypatch):
    """Kiểm tra list sắp mới tạo trước theo thứ tự chèn, kể cả khi created_at trùng nhau (Windows)."""
    # Đóng băng đồng hồ: mọi ticket cùng created_at → sort theo created_at sẽ ra sai thứ tự.
    frozen = datetime(2026, 11, 19, tzinfo=UTC)
    monkeypatch.setattr(routes, "_now", lambda: frozen)

    ids_created = [_create(api).json()["ticket"]["ticket_id"] for _ in range(3)]

    ids = [v["ticket"]["ticket_id"] for v in api.get("/api/v1/tickets", headers=ANALYST).json()]
    assert ids == ids_created[::-1]


def test_manager_only_sees_own_tickets(api, second_manager):
    """Kiểm tra Manager chỉ thấy ticket mình tạo; Analyst thấy cả hàng đợi."""
    mine = _create(api, headers=MANAGER).json()["ticket"]["ticket_id"]
    other = _create(api, headers=MANAGER_2).json()["ticket"]["ticket_id"]

    mgr_ids = [v["ticket"]["ticket_id"] for v in api.get("/api/v1/tickets", headers=MANAGER).json()]
    ana_ids = {v["ticket"]["ticket_id"] for v in api.get("/api/v1/tickets", headers=ANALYST_MKT).json()}

    assert mgr_ids == [mine]
    assert ana_ids == {mine, other}


def test_manager_gets_404_for_other_managers_ticket(api, second_manager):
    """Kiểm tra Manager xem ticket người khác → 404 (không lộ ticket tồn tại), chủ ticket vẫn xem được."""
    other = _create(api, headers=MANAGER_2).json()["ticket"]["ticket_id"]

    assert api.get(f"/api/v1/tickets/{other}", headers=MANAGER).status_code == 404
    assert api.get(f"/api/v1/tickets/{other}", headers=MANAGER_2).status_code == 200


# ---------------------------------------------------------------------------
# Validator của TicketCreate / Ticket / Error / TicketView (src/models/schemas.py)
# ---------------------------------------------------------------------------

_NOW = datetime(2026, 11, 19, tzinfo=UTC)


def _ticket(status, **extra):
    return Ticket(
        ticket_id="t1", created_by="mgr_01", question="q", status=status,
        created_at=_NOW, updated_at=_NOW, **extra,
    )


def _err(code, **extra):
    return Error(code=code, message="Thông báo lỗi", **extra)


def test_ticket_create_defaults():
    """Kiểm tra giá trị mặc định grain=month, priority=normal, period_hint=None."""
    req = TicketCreate(question="q")
    assert (req.grain, req.priority, req.period_hint) == ("month", "normal", None)


@pytest.mark.parametrize("hint", ["2026-W01", "2026-W43", "2026-W53"])  # 2026 có 53 tuần ISO
def test_ticket_create_accepts_week_period_hint(hint):
    """Kiểm tra ISO week hợp lệ khi grain=week, gồm cả W53 của năm có 53 tuần."""
    assert TicketCreate(question="q", grain="week", period_hint=hint).period_hint == hint


@pytest.mark.parametrize(
    ("grain", "hint"),
    [
        ("month", "2026-10\n"),
        ("week", "2026-W43\n"),
        ("week", "2025-W53"),  # regex cho qua, nhưng 2025 chỉ có 52 tuần
        ("week", "2026-W00"),
        ("week", "2026-W54"),
    ],
)
def test_ticket_create_rejects_bad_period_hint(grain, hint):
    """Kiểm tra period_hint có \\n cuối hoặc tuần ISO không tồn tại bị chặn."""
    with pytest.raises(ValidationError):
        TicketCreate(question="q", grain=grain, period_hint=hint)


def test_ticket_rejects_naive_datetime():
    """Kiểm tra created_at / updated_at không có timezone bị chặn (AwareDatetime)."""
    naive = datetime(2026, 11, 19)
    fields = dict(ticket_id="t1", created_by="mgr_01", question="q", status="published")
    with pytest.raises(ValidationError):
        Ticket(**fields, created_at=naive, updated_at=_NOW)
    with pytest.raises(ValidationError):
        Ticket(**fields, created_at=_NOW, updated_at=naive)


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "published", "feedback": "lý do"},  # feedback chỉ khi rejected
        {"status": "rejected", "updated_at": _NOW - timedelta(seconds=1)},
    ],
)
def test_ticket_rejects_invalid_fields(extra):
    """Kiểm tra Ticket chặn feedback sai status và updated_at trước created_at."""
    fields = dict(ticket_id="t1", created_by="mgr_01", question="q", created_at=_NOW, updated_at=_NOW)
    with pytest.raises(ValidationError):
        Ticket(**{**fields, **extra})


@pytest.mark.parametrize(
    "kwargs",
    [
        {"code": "source_error", "denied_domains": ["sales"]},  # denied_domains chỉ cho forbidden
        {"code": "forbidden"},  # forbidden thiếu denied_domains
        {"code": "needs_clarification"},  # thiếu suggestions
    ],
)
def test_error_rejects_invalid_fields(kwargs):
    """Kiểm tra Error ép field riêng theo code."""
    with pytest.raises(ValidationError):
        _err(**kwargs)


@pytest.mark.parametrize(
    ("status", "error"),
    [
        ("needs_clarification", _err("needs_clarification", suggestions=["Tháng 10/2026"])),
        ("unsupported", _err("unsupported")),
        ("unsupported", _err("write_not_allowed")),
        ("awaiting_plan_approval", None),
        ("awaiting_plan_approval", _err("too_broad", suggestions=["Thu hẹp kênh"])),
        ("awaiting_report_review", None),
        ("published", None),
        ("rejected", None),
        ("failed", _err("source_error")),
        ("failed", _err("grain_error")),
    ],
)
def test_ticket_view_accepts_valid_status_error(status, error):
    """Kiểm tra mọi cặp (status, error) hợp lệ theo bảng mục 3 đều qua validator."""
    TicketView(ticket=_ticket(status), error=error)


@pytest.mark.parametrize(
    ("status", "error"),
    [
        ("needs_clarification", None),  # bắt buộc có error
        ("needs_clarification", _err("unsupported")),
        ("unsupported", None),
        ("unsupported", _err("source_error")),
        ("failed", None),
        ("failed", _err("too_broad")),
        ("awaiting_plan_approval", _err("source_error")),  # chỉ too_broad
        ("awaiting_plan_approval", _err("forbidden", denied_domains=["sales"])),  # forbidden là body 403
        ("awaiting_report_review", _err("source_error")),  # không được có error
        ("published", _err("source_error")),
        ("rejected", _err("unsupported")),
    ],
)
def test_ticket_view_rejects_invalid_status_error(status, error):
    """Kiểm tra cặp (status, error) sai bảng mục 3 bị chặn bằng ValidationError."""
    with pytest.raises(ValidationError):
        TicketView(ticket=_ticket(status), error=error)


# ---------------------------------------------------------------------------
# Validator của field mới trên Ticket + model Gate 1 / Gate 2 (contract mục 4–5)
# ---------------------------------------------------------------------------


def _plan(revision=1):
    return QueryPlan.model_validate({
        "status": "awaiting_approval",
        "revision": revision,
        "domains": ["marketing", "sales"],
        "metrics": ["reconciled_roas"],
        "operations": [{"op": "ratio", "args": {"name": "reconciled_roas", "num": "reconciled_revenue", "den": "ad_spend"}}],
        "params": {"period_start": "2026-10-01", "period_end": "2026-11-01", "attribution": "linear", "currency": "VND"},
        "summary": "Reconciled ROAS theo campaign",
        "queries": [
            {
                "query_id": f"q_{domain}_1", "domain": domain, "period": "2026-10", "source": "postgres",
                "template_id": domain, "template_version": 1, "kind": "template", "sql": "SELECT 1",
                "est_cost": {"rows_scanned": 0},
            }
            for domain in ("marketing", "sales")
        ],
    })


def _domain_result():
    return DomainResult(
        query_id="q_marketing_1", domain="marketing", status="ok",
        columns=["period", "campaign_id"], rows=[["2026-10", "tt_3007"]], elapsed_ms=3,
    )


def _evidence(revision=1, number="skipped", **extra):
    return EvidenceBundle(
        plan_revision=revision, domain_results=[_domain_result()], rows=[],
        checks={"grain": "pass", "number": number}, **extra,
    )


def _draft(revision=1, summary_text=None, number="skipped"):
    return DraftReport(report_id="rp_1", summary_text=summary_text, evidence=_evidence(revision, number))


def _published(**extra):
    fields = dict(
        report_id="rp_1", summary_text="Tóm tắt", rows=[], approved_by="ana_all", published_at=_NOW,
        sources=[{"domain": "marketing", "tables": [], "metric_definition": "Reported ROAS", "template_id": "mkt"}],
    )
    return PublishedReport(**{**fields, **extra})


def test_ticket_keeps_create_fields_with_defaults():
    """Kiểm tra Ticket có priority / grain / period_hint, mặc định giống TicketCreate."""
    assert (_ticket("published").priority, _ticket("published").grain, _ticket("published").period_hint) == (
        "normal", "month", None,
    )
    week = _ticket("published", priority="high", grain="week", period_hint="2026-W43")
    assert (week.priority, week.grain, week.period_hint) == ("high", "week", "2026-W43")


@pytest.mark.parametrize(
    "extra",
    [
        {"grain": "week", "period_hint": "2026-10"},  # hint kiểu tháng nhưng grain=week
        {"period_hint": "2026-W43"},  # grain mặc định month
        {"priority": "urgent"},
    ],
)
def test_ticket_rejects_bad_create_fields(extra):
    """Kiểm tra Ticket áp cùng luật period_hint theo grain như TicketCreate."""
    with pytest.raises(ValidationError):
        _ticket("published", **extra)


@pytest.mark.parametrize("body", [{"choice": "   "}, {"choice": ""}, {}, {"choice": "Tháng 10/2026", "x": 1}])
def test_clarification_answer_rejects_invalid_body(body):
    """Kiểm tra choice rỗng / toàn khoảng trắng / thiếu / kèm field lạ → lỗi (422 ở route)."""
    with pytest.raises(ValidationError):
        ClarificationAnswer.model_validate(body)


@pytest.mark.parametrize("body", [{"confirm": True, "choice": "Tháng 10/2026"}, {"confirm": False}])
def test_clarification_answer_needs_exactly_one_of_confirm_or_choice(body):
    """Kiểm tra confirm=true kèm choice, hoặc confirm=false thiếu choice → lỗi (422 ở route)."""
    with pytest.raises(ValidationError):
        ClarificationAnswer.model_validate(body)


@pytest.mark.parametrize(
    ("body", "expected"),
    [({"confirm": True}, (None, True)), ({"choice": "Tháng 10/2026"}, ("Tháng 10/2026", False))],
)
def test_clarification_answer_accepts_confirm_or_choice(body, expected):
    """Kiểm tra 2 body hợp lệ: bấm [Đúng] (chỉ confirm) và "Chat thêm" (chỉ choice, như cũ)."""
    answer = ClarificationAnswer.model_validate(body)
    assert (answer.choice, answer.confirm) == expected


_PROPOSAL = {
    "interpretation": "Ý bạn là: ROAS đối soát tháng 10/2026, không tính Facebook?",
    "slots": {"metric": "reconciled_roas", "period": "2026-10", "channels": None, "exclude_channels": ["facebook"]},
}


def test_error_proposal_round_trips_with_needs_clarification():
    """Kiểm tra Error.proposal hợp lệ với needs_clarification và giữ suggestions như cũ."""
    error = Error(code="needs_clarification", message=_PROPOSAL["interpretation"], suggestions=["Chat thêm"],
                  proposal=_PROPOSAL)
    assert error.proposal.slots.exclude_channels == ["facebook"]
    assert Error.model_validate(error.model_dump()) == error


@pytest.mark.parametrize("code", ["unsupported", "too_broad", "source_error"])
def test_error_proposal_rejected_for_other_codes(code):
    """Kiểm tra proposal chỉ đi với needs_clarification; code khác → ValidationError."""
    with pytest.raises(ValidationError, match="proposal"):
        Error(code=code, message="x", suggestions=["a"], proposal=_PROPOSAL)


def test_plan_decision_approve_needs_no_feedback():
    """Kiểm tra approve hợp lệ chỉ với action + revision (ví dụ mục 6.1 bước ④)."""
    decision = PlanDecision.model_validate_json('{"action": "approve", "revision": 1}')
    assert (decision.feedback, decision.confirmed_variants) == (None, None)


@pytest.mark.parametrize(
    "body",
    [
        '{"action": "revise", "revision": 1}',  # revise thiếu feedback
        '{"action": "reject", "revision": 1, "feedback": "  "}',  # feedback toàn khoảng trắng
        '{"action": "approve", "revision": "1"}',  # strict: không ép string thành int
        '{"action": "approve", "revision": true}',
        '{"action": "approve", "revision": 0}',
        '{"action": "publish", "revision": 1}',
        '{"action": "approve", "revision": 1, "sql": "DROP TABLE x"}',
    ],
)
def test_decisions_reject_invalid_body(body):
    """Kiểm tra cả PlanDecision lẫn ReportDecision chặn body sai (422 ở route)."""
    for model in (PlanDecision, ReportDecision):
        with pytest.raises(ValidationError):
            model.model_validate_json(body)


def test_report_decision_rejects_blank_edited_summary():
    """Kiểm tra edited_summary toàn khoảng trắng bị chặn (publish ra summary rỗng)."""
    with pytest.raises(ValidationError):
        ReportDecision(action="approve", revision=1, edited_summary="   ")


def test_draft_report_without_aggregator_is_valid():
    """Kiểm tra DraftReport kiểu RawReportBuilder: rows rỗng, summary null, number skipped."""
    draft = _draft()
    assert (draft.summary_text, draft.evidence.rows, draft.evidence.checks.number) == (None, [], "skipped")


@pytest.mark.parametrize(
    ("summary_text", "number"),
    [("Tóm tắt", "fail"), (None, "pass")],  # fail phải null; pass phải có lời
)
def test_draft_report_summary_must_match_number_check(summary_text, number):
    """Kiểm tra summary_text khớp checks.number (contract mục 5 › DraftReport)."""
    with pytest.raises(ValidationError):
        _draft(summary_text=summary_text, number=number)


def test_evidence_rejects_rows_when_grain_fails():
    """Kiểm tra grain=fail thì không được có dòng đã join."""
    row = {
        "period": "2026-10", "campaign_id": "tt_3007", "campaign_name": "TikTok", "channel": "tiktok",
        "ad_spend": 1, "attributed_revenue": 1, "reconciled_revenue": 1, "reported_roas": 1, "reconciled_roas": 1,
        "currency": "VND",
    }
    with pytest.raises(ValidationError):
        EvidenceBundle(
            plan_revision=1, domain_results=[_domain_result()], rows=[row], checks={"grain": "fail", "number": "skipped"},
        )
    with pytest.raises(ValidationError):  # phải có ít nhất 1 bảng thô
        EvidenceBundle(plan_revision=1, domain_results=[], rows=[], checks={"grain": "pass", "number": "skipped"})


@pytest.mark.parametrize("extra", [{"summary_text": "  "}, {"sources": []}, {"published_at": datetime(2026, 11, 21)}])
def test_published_report_rejects_invalid_fields(extra):
    """Kiểm tra PublishedReport bắt buộc summary có chữ, ≥ 1 source, published_at có timezone."""
    with pytest.raises(ValidationError):
        _published(**extra)


def test_ticket_view_analyst_gate2_round_trips_json():
    """Kiểm tra view Analyst ở Gate 2 (plan + draft) serialize JSON rồi parse lại vẫn bằng nhau."""
    view = TicketView(ticket=_ticket("awaiting_report_review"), plan=_plan(), draft_report=_draft())
    assert TicketView.model_validate_json(view.model_dump_json()) == view


@pytest.mark.parametrize(
    "kwargs",
    [
        {"ticket": _ticket("awaiting_plan_approval"), "draft_report": _draft()},  # draft chỉ ở Gate 2
        {"ticket": _ticket("awaiting_report_review"), "published_report": _published()},
        {"ticket": _ticket("awaiting_report_review"), "plan": _plan(revision=2), "draft_report": _draft(revision=1)},
    ],
)
def test_ticket_view_rejects_report_in_wrong_status(kwargs):
    """Kiểm tra draft / published report sai status, hoặc draft lệch revision với plan → lỗi."""
    with pytest.raises(ValidationError):
        TicketView(**kwargs)


def test_ticket_view_allows_filtered_views():
    """Kiểm tra view đã lọc (Manager / Analyst thiếu quyền) không bắt buộc có plan, draft."""
    TicketView(ticket=_ticket("awaiting_report_review"))
    TicketView(ticket=_ticket("published"), published_report=_published())


# ---------------------------------------------------------------------------
# Integration: POST /tickets → Planner (stub LLM) → _TICKETS → GET /tickets, GET /tickets/{id}
# Chạy thật toàn bộ route + auth + validator + store; chỉ thay mgr_02, đồng hồ, Planner (khi ép lỗi).
# ---------------------------------------------------------------------------


@pytest.fixture
def fake_clock(monkeypatch):
    """Thay routes._now bằng đồng hồ tăng 1s mỗi lần gọi để thứ tự created_at xác định."""
    ticks = iter(datetime(2026, 11, 19, 8, 0, tzinfo=UTC) + timedelta(seconds=i) for i in range(100))
    monkeypatch.setattr(routes, "_now", lambda: next(ticks))


def _ids(views):
    return [v["ticket"]["ticket_id"] for v in views]


def test_flow_two_managers_and_analyst_queue(api, second_manager, fake_clock):
    """Kiểm tra luồng demo: 2 manager tạo ticket → analyst thấy cả hàng đợi, mỗi manager chỉ thấy của mình."""
    clear = _create(api, headers=MANAGER).json()
    vague = _create(api, body=VAGUE_BODY, headers=MANAGER).json()
    other = _create(api, body={**VAGUE_BODY, "period_hint": "2026-10"}, headers=MANAGER_2).json()

    # Analyst: hàng đợi đủ 3 ticket, mới nhất trước.
    queue = api.get("/api/v1/tickets", headers=ANALYST).json()
    assert _ids(queue) == [other["ticket"]["ticket_id"], vague["ticket"]["ticket_id"], clear["ticket"]["ticket_id"]]

    # Lọc trạng thái: chỉ ticket mơ hồ, còn nguyên chip lựa chọn để Manager chọn.
    pending = api.get("/api/v1/tickets?status=needs_clarification", headers=ANALYST).json()
    assert pending == [vague]
    assert pending[0]["error"]["suggestions"]

    # Manager 1: chỉ 2 ticket của mình, không lộ câu hỏi của mgr_02.
    mine = api.get("/api/v1/tickets", headers=MANAGER).json()
    assert _ids(mine) == [vague["ticket"]["ticket_id"], clear["ticket"]["ticket_id"]]
    assert all(v["ticket"]["created_by"] == "mgr_01" for v in mine)

    # Lọc theo status cũng áp quyền xem: mgr_02 lọc awaiting_plan_approval không thấy ticket của mgr_01.
    mgr2_ready = api.get("/api/v1/tickets?status=awaiting_plan_approval", headers=MANAGER_2).json()
    assert mgr2_ready == [other]

    # GET theo id trả đúng bản đã tạo; chéo manager → 404.
    for view in (clear, vague):
        assert api.get(f"/api/v1/tickets/{view['ticket']['ticket_id']}", headers=MANAGER).json() == view
    assert api.get(f"/api/v1/tickets/{clear['ticket']['ticket_id']}", headers=MANAGER_2).status_code == 404


def test_flow_created_ticket_fields_round_trip(api, fake_clock):
    """Kiểm tra field server sinh (uuid, thời gian ISO có timezone) giữ nguyên qua store → GET."""
    created = _create(api).json()["ticket"]
    fetched = api.get(f"/api/v1/tickets/{created['ticket_id']}", headers=ANALYST).json()["ticket"]

    assert fetched == created
    assert str(uuid.UUID(created["ticket_id"])) == created["ticket_id"]
    created_at = datetime.fromisoformat(created["created_at"])
    assert created_at == datetime(2026, 11, 19, 8, 0, tzinfo=UTC)
    assert created["updated_at"] == created["created_at"]
    assert created["assigned_analyst"] is None and created["feedback"] is None


def test_flow_same_question_twice_creates_two_tickets(api):
    """Kiểm tra gửi lại cùng câu hỏi tạo ticket mới (id khác), không ghi đè ticket cũ."""
    first = _create(api).json()["ticket"]["ticket_id"]
    second = _create(api).json()["ticket"]["ticket_id"]

    assert first != second
    assert set(_ids(api.get("/api/v1/tickets", headers=MANAGER).json())) == {first, second}


def test_flow_empty_store_lists_nothing(api):
    """Kiểm tra store rỗng → list [] cho cả 2 role, không lỗi."""
    assert api.get("/api/v1/tickets", headers=MANAGER).json() == []
    assert api.get("/api/v1/tickets", headers=ANALYST).json() == []


@pytest.mark.parametrize(
    "question",
    [
        # "ROAS lệch" (không phải "ROAS thấp"): stub luôn trả UC03, câu cần bằng chứng gap mới ra plan
        unicodedata.normalize("NFD", "Campaign nào ROAS lệch?"),  # gõ kiểu tổ hợp dấu
        "CAMPAIGN NÀO ROAS LỆCH?",
    ],
)
def test_flow_vietnamese_question_stored_verbatim(api, question):
    """Kiểm tra câu hỏi NFD / viết hoa giữ nguyên chữ Manager gõ (NFD lưu thành NFC, nhìn y hệt), vẫn ra plan."""
    created = _create(api, body={"question": question, "period_hint": "2026-10"}).json()
    fetched = api.get(f"/api/v1/tickets/{created['ticket']['ticket_id']}", headers=ANALYST).json()

    assert fetched["ticket"]["status"] == "awaiting_plan_approval"
    assert fetched["ticket"]["question"] == unicodedata.normalize("NFC", question)


def test_flow_max_length_question_round_trips(api):
    """Kiểm tra câu hỏi đúng 2000 ký tự (biên trên) được nhận và GET lại đủ, không bị cắt."""
    question = ("tháng " * 400)[:2000]
    created = _create(api, body={"question": question}).json()
    fetched = api.get(f"/api/v1/tickets/{created['ticket']['ticket_id']}", headers=MANAGER).json()

    assert len(fetched["ticket"]["question"]) == 2000
    assert fetched["ticket"]["question"] == question


def test_flow_week_grain_with_iso_week_hint(api):
    """Kiểm tra grain=week + period_hint ISO week đi trọn luồng tới GET."""
    created = _create(api, body={**VAGUE_BODY, "grain": "week", "period_hint": "2026-W43"}).json()
    assert created["ticket"]["status"] == "awaiting_plan_approval"
    assert api.get(f"/api/v1/tickets/{created['ticket']['ticket_id']}", headers=ANALYST).status_code == 200


def test_flow_rejected_requests_leave_no_ticket(api):
    """Kiểm tra request bị chặn (401/403/422) giữa luồng không để rác trong store, list vẫn rỗng."""
    assert _create(api, headers={}).status_code == 401
    assert _create(api, headers=ANALYST).status_code == 403
    assert _create(api, body={**CLEAR_BODY, "sql": "DROP TABLE x"}).status_code == 422

    assert routes._TICKETS == {}
    assert api.get("/api/v1/tickets", headers=ANALYST).json() == []


def test_flow_planner_llm_failure_returns_502_without_storing(api):
    """Kiểm tra LLM của Planner lỗi → 502 planner_error (không lộ lý do kỹ thuật), ticket không được lưu."""

    def broken_llm(_messages):
        raise RuntimeError("provider down")

    app.dependency_overrides[routes.get_planner_llm] = lambda: RunnableLambda(broken_llm)

    resp = api.post("/api/v1/tickets", json=CLEAR_BODY, headers=MANAGER)

    assert resp.status_code == 502
    assert resp.json() == {"code": "planner_error", "message": "Planner tạm thời lỗi, vui lòng thử lại."}
    assert routes._TICKETS == {}
    assert api.get("/api/v1/tickets", headers=ANALYST).json() == []


def test_flow_planner_invalid_output_twice_returns_502_with_rephrase_hint(api):
    """Kiểm tra LLM trả field lạ cả 2 lần → 502 planner_error kèm gợi ý diễn đạt lại, ticket không được lưu."""
    calls = []

    def invalid_llm(messages):
        calls.append(messages)
        return AIMessage(content=json.dumps({"status": "ready", "sql": "DROP TABLE orders"}))

    app.dependency_overrides[routes.get_planner_llm] = lambda: RunnableLambda(invalid_llm)

    resp = api.post("/api/v1/tickets", json=CLEAR_BODY, headers=MANAGER)

    assert len(calls) == 2  # retry đúng 1 lần rồi dừng
    assert resp.status_code == 502
    assert resp.json() == {"code": "planner_error", "message": routes.INVALID_PLANNER_OUTPUT_MESSAGE}
    assert "Chi phí quảng cáo tháng 10/2026" in resp.json()["message"]
    assert routes._TICKETS == {}
    assert api.get("/api/v1/tickets", headers=ANALYST).json() == []
