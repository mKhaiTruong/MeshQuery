"""Test route HTTP: endpoint cũ (legacy), /tickets theo docs/api_contract.md mục 1–2, integration qua store RAM."""

import json
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import openai
import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from src.api import routes
from src.main import app
from src.models.schemas import (
    TicketView,
)
from src.services.llm import stub_planner_llm
from src.services.llm_cache import LLMCacheMissError
from src.services.pipeline_monitor import MONITOR
from src.services.report_regeneration import ReportRegenerationError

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
    """Thêm manager `mgr_02` vào USERS chỉ trong phạm vi 1 test."""
    monkeypatch.setitem(routes.USERS, "mgr_02", routes.AuthUser("mgr_02", "manager", frozenset()))


@pytest.mark.asyncio
async def test_health(client):
    response = await client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "path"), [("post", "/api/v1/chat"), ("post", "/api/v1/chat/resume"), ("get", "/api/v1/status")]
)
async def test_removed_template_routes_stay_gone(client, method, path):
    """Kiểm tra route ReAct /chat của template (đã xoá 2026-12-21) không quay lại: 404, không nằm trong OpenAPI."""
    response = await getattr(client, method)(path)
    assert response.status_code == 404
    assert path not in (await client.get("/openapi.json")).json()["paths"]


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

    # 3 câu khác nhau: câu y hệt còn đang chờ thì nhập vào ticket cũ, không ra ticket mới.
    bodies = [{**CLEAR_BODY, "priority": "high"}, CLEAR_BODY, {**CLEAR_BODY, "question": CLEAR_BODY["question"] + " Chỉ kênh TikTok."}]
    ids_created = [_create(api, body).json()["ticket"]["ticket_id"] for body in bodies]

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


def test_flow_same_question_twice_is_one_ticket_until_the_analyst_decides(api):
    """Gửi lại câu còn đang chờ → đúng ticket cũ, Analyst chỉ có 1 thẻ; bị từ chối rồi thì gửi lại ra ticket mới."""
    first = _create(api).json()["ticket"]["ticket_id"]
    assert _create(api).json()["ticket"]["ticket_id"] == first
    assert _ids(api.get("/api/v1/tickets", headers=ANALYST).json()) == [first]

    reject = {"action": "reject", "revision": 1, "feedback": "Trùng"}
    assert api.post(f"/api/v1/tickets/{first}/plan/decision", json=reject, headers=ANALYST).status_code == 200
    second = _create(api).json()["ticket"]["ticket_id"]
    assert second != first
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


def test_replay_mode_says_there_is_no_recording(api):
    """Chế độ phát lại gặp câu chưa ghi: bấm lại vô ích, nên không được báo "thử lại" như lỗi mạng."""

    def not_recorded(_messages):
        raise LLMCacheMissError("prompt not recorded")

    app.dependency_overrides[routes.get_planner_llm] = lambda: RunnableLambda(not_recorded)
    resp = api.post("/api/v1/tickets", json=CLEAR_BODY, headers=MANAGER)
    assert resp.status_code == 502
    assert resp.json() == {"code": "planner_error", "message": routes.NOT_RECORDED_MESSAGE}
    assert "thử lại" not in routes.NOT_RECORDED_MESSAGE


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


def test_flow_blocked_route_returns_503_with_a_wait_time(api):
    """OpenRouter từ chối vì đường mạng (đã thử lại hết lượt) → 503 provider_busy, nói rõ chờ mấy phút, không lưu ticket."""

    def blocked_llm(_messages):
        request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
        raise openai.PermissionDeniedError(
            "Error code: 403 - This model is not available in your region.",
            response=httpx.Response(403, request=request), body=None,
        )

    app.dependency_overrides[routes.get_planner_llm] = lambda: RunnableLambda(blocked_llm)

    resp = api.post("/api/v1/tickets", json=CLEAR_BODY, headers=MANAGER)

    assert resp.status_code == 503 and resp.headers["Retry-After"] == "120"
    assert resp.json() == {"code": "provider_busy", "message": "Đường tới AI đang kẹt xe, vui lòng thử lại sau 2 phút."}
    assert routes._TICKETS == {}


def test_flow_an_ai_account_without_money_does_not_say_try_again(api):
    """Hết tiền ở nhà cung cấp: gửi lại vô ích, nên không được bảo "thử lại"; không lưu ticket."""

    def unpaid_llm(_messages):
        request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
        raise openai.PermissionDeniedError(
            "Error code: 403 - Workspace lifetime budget of $5.00 exceeded. Contact your org admin.",
            response=httpx.Response(403, request=request), body=None,
        )

    app.dependency_overrides[routes.get_planner_llm] = lambda: RunnableLambda(unpaid_llm)
    counted = MONITOR.snapshot().get("api_error", {}).get("provider_unpaid", 0)

    resp = api.post("/api/v1/tickets", json=CLEAR_BODY, headers=MANAGER)

    assert resp.status_code == 503 and "Retry-After" not in resp.headers
    assert resp.json()["code"] == "provider_unpaid" and "hết hạn mức" in resp.json()["message"]
    assert routes._TICKETS == {}
    assert MONITOR.snapshot()["api_error"]["provider_unpaid"] == counted + 1  # what the alert rule listens to
    assert b"provider_unpaid" in routes._build_error_response(ReportRegenerationError("provider_unpaid"), "t1").body


def test_blocked_route_while_rewording_a_report_is_not_called_a_report_error():
    response = routes._build_error_response(ReportRegenerationError("provider_busy"), "t1")
    assert response.status_code == 503 and b"provider_busy" in response.body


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
