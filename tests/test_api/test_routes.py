import unicodedata
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.api import routes
from src.main import app
from src.models.schemas import Error, Ticket, TicketCreate, TicketView

MANAGER = {"X-Role": "manager", "X-User": "mgr_01"}
MANAGER_2 = {"X-Role": "manager", "X-User": "mgr_02"}
ANALYST = {"X-Role": "analyst", "X-User": "ana_all"}
ANALYST_MKT = {"X-Role": "analyst", "X-User": "ana_mkt"}

CLEAR_BODY = {"question": "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"}
VAGUE_BODY = {"question": "Campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"}


@pytest.fixture
def api():
    """Tạo TestClient đồng bộ cho các endpoint contract MeshQuery."""
    return TestClient(app)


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


@pytest.mark.asyncio
async def test_chat_empty_message(client):
    response = await client.post("/api/v1/chat", json={"message": ""})
    assert response.status_code == 422  # Validation error


@pytest.mark.asyncio
async def test_agent_status(client):
    response = await client.get("/api/v1/status")
    assert response.status_code == 200


@pytest.mark.asyncio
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
async def test_resume_requires_session_id(client):
    response = await client.post("/api/v1/chat/resume", json={"resume": "approve"})
    assert response.status_code == 422


@pytest.mark.asyncio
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
# Endpoint /tickets (docs/api_contract.md mục 1–2, MOCK MVP1)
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
    """Kiểm tra ticket vừa tạo được lưu vào store và GET theo id trả lại đúng nó."""
    created = _create(api).json()
    ticket_id = created["ticket"]["ticket_id"]

    for headers in (MANAGER, ANALYST):
        resp = api.get(f"/api/v1/tickets/{ticket_id}", headers=headers)
        assert resp.status_code == 200
        assert resp.json() == created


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
# Integration: POST /tickets → mock Planner → _TICKETS → GET /tickets, GET /tickets/{id}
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
    assert pending[0]["error"]["suggestions"] == routes._CLARIFY_SUGGESTIONS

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
        unicodedata.normalize("NFD", "Tháng 10, campaign nào ROAS thấp?"),  # gõ kiểu tổ hợp dấu
        "THÁNG 10 CAMPAIGN NÀO ROAS THẤP?",
    ],
)
def test_flow_planner_normalizes_vietnamese(api, question):
    """Kiểm tra Planner nhận "tháng" dù viết hoa / NFD, và câu hỏi lưu nguyên văn như Manager gõ."""
    created = _create(api, body={"question": question}).json()
    fetched = api.get(f"/api/v1/tickets/{created['ticket']['ticket_id']}", headers=ANALYST).json()

    assert fetched["ticket"]["status"] == "awaiting_plan_approval"
    assert fetched["ticket"]["question"] == question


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


def test_flow_planner_output_invalid_returns_500_without_storing(monkeypatch):
    """Kiểm tra Planner trả cặp (status, error) sai bảng mục 3 → 500, ticket không được lưu."""
    monkeypatch.setattr(routes, "_mock_planner", lambda request: ("failed", None))  # failed bắt buộc có error
    api = TestClient(app, raise_server_exceptions=False)

    resp = api.post("/api/v1/tickets", json=CLEAR_BODY, headers=MANAGER)

    assert resp.status_code == 500
    assert routes._TICKETS == {}
    assert api.get("/api/v1/tickets", headers=ANALYST).json() == []
