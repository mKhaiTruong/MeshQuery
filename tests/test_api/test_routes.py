import asyncio

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.api.routes import _mock_q1_plan, get_session_store
from src.main import app
from src.models.schemas import CatalogResponse, QueryResponse
from src.services.session_store import SessionStore

Q1_BODY = {"message": "Tháng 10/2026, theo từng region_code: số xe bán hợp lệ và số chuyến gọi xe hoàn tất?"}
USER_ALL = {"X-Role": "user", "X-User": "demo_all"}
USER_CAR = {"X-Role": "user", "X-User": "demo_car"}
OWNER = {"X-Role": "domain_owner"}


@pytest.fixture
def store():
    """Tạo SessionStore rỗng riêng cho từng test (không dính session của test khác)."""
    return SessionStore()


@pytest.fixture
def api(store):
    """Tạo TestClient đồng bộ, app dùng `store` của test thay cho store dùng chung."""
    app.dependency_overrides[get_session_store] = lambda: store
    yield TestClient(app)
    app.dependency_overrides.pop(get_session_store, None)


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
    from src.api import routes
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
    from src.api import routes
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
# Endpoint contract MeshQuery: /query, /decision, /catalog (mock Q1)
# ---------------------------------------------------------------------------


def _decide(api, session_id, action, headers=USER_ALL, **extra):
    return api.post(f"/api/v1/query/{session_id}/decision", json={"action": action, **extra}, headers=headers)


def _new_session(api, headers=USER_ALL):
    """Tạo session chờ duyệt qua /query, trả session_id."""
    resp = api.post("/api/v1/query", json=Q1_BODY, headers=headers)
    assert resp.json()["status"] == "awaiting_approval"
    return resp.json()["session_id"]


def test_q1_happy_path_query_then_approve(api):
    """Kiểm tra luồng Q1: plan bằng lời chờ duyệt → approve → done, SQL chỉ nằm ở sources."""
    resp = api.post("/api/v1/query", json=Q1_BODY, headers=USER_ALL)
    assert resp.status_code == 200
    body = resp.json()
    QueryResponse.model_validate(body)
    assert body["status"] == "awaiting_approval"
    assert body["result"] is None and body["error"] is None
    assert body["plan"]["summary"]
    assert {sq["domain"] for sq in body["plan"]["sub_queries"]} == {"car_sales", "ride_hailing"}
    for sq in body["plan"]["sub_queries"]:
        assert "sql" not in sq and "est_cost" not in sq

    done = _decide(api, body["session_id"], "approve")
    assert done.status_code == 200
    done_body = done.json()
    QueryResponse.model_validate(done_body)
    assert done_body["status"] == "done"
    assert done_body["session_id"] == body["session_id"]
    assert done_body["result"]["answer_text"]
    assert all(src["sql"].startswith("SELECT") for src in done_body["result"]["sources"])
    assert "sql_by_domain" not in done_body["result"]


def test_query_keeps_client_session_id(api):
    """Kiểm tra client gửi session_id thì server giữ nguyên, không sinh mới."""
    resp = api.post("/api/v1/query", json={**Q1_BODY, "session_id": "s-123"}, headers=USER_ALL)
    assert resp.json()["session_id"] == "s-123"


def test_reject_returns_rejected_without_result(api):
    """Kiểm tra reject → rejected, có plan nhưng không có result / error."""
    resp = _decide(api, _new_session(api), "reject", feedback="Sai tháng")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "rejected"
    assert body["plan"] is not None
    assert body["result"] is None and body["error"] is None


def test_edit_returns_501(api):
    """Kiểm tra action edit chưa hỗ trợ ở demo → HTTP 501."""
    assert _decide(api, "s-1", "edit").status_code == 501


def test_demo_car_query_q1_is_forbidden_early(api):
    """Kiểm tra demo_car hỏi Q1 → forbidden ngay ở /query (RBAC mức domain), không cần approve."""
    resp = api.post("/api/v1/query", json=Q1_BODY, headers=USER_CAR)
    assert resp.status_code == 200
    body = resp.json()
    QueryResponse.model_validate(body)
    assert body["status"] == "forbidden"
    assert body["plan"] is not None and body["result"] is None
    assert body["error"]["code"] == "forbidden"
    assert body["error"]["denied_domains"] == ["ride_hailing"]


def test_demo_car_approve_is_forbidden_layer_two(api, store):
    """Kiểm tra RBAC lớp 2: session của demo_car lỡ có plan Q1 → approve vẫn bị chặn.

    Qua API thì demo_car không tạo được session Q1 (bị chặn ở /query), nên ghi thẳng vào store
    để giả lập trường hợp lớp 1 bị lọt.
    """
    asyncio.run(store.create("s-car", "demo_car", _mock_q1_plan()))
    body = _decide(api, "s-car", "approve", headers=USER_CAR).json()
    assert body["status"] == "forbidden"
    assert body["result"] is None


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Role": "admin"},
        {"X-Role": "user"},
        {"X-Role": "user", "X-User": "bob"},
    ],
    ids=["thieu-role", "role-la", "user-thieu-x-user", "x-user-la"],
)
def test_query_bad_auth_headers_return_401(api, headers):
    """Kiểm tra thiếu / sai X-Role, hoặc role user mà thiếu / sai X-User → 401."""
    assert api.post("/api/v1/query", json=Q1_BODY, headers=headers).status_code == 401


def test_domain_owner_cannot_query_or_decide(api):
    """Kiểm tra domain_owner gọi /query hoặc /decision → 403."""
    assert api.post("/api/v1/query", json=Q1_BODY, headers=OWNER).status_code == 403
    assert _decide(api, "s-1", "approve", headers=OWNER).status_code == 403


def test_catalog_only_for_domain_owner(api):
    """Kiểm tra /catalog: owner → 200 đúng schema, user → 403, thiếu role → 401."""
    resp = api.get("/api/v1/catalog", headers=OWNER)
    assert resp.status_code == 200
    domains = CatalogResponse.model_validate(resp.json()).domains
    assert {d.domain for d in domains} == {"car_sales", "ride_hailing"}
    assert api.get("/api/v1/catalog", headers=USER_ALL).status_code == 403
    assert api.get("/api/v1/catalog").status_code == 401


def test_invalid_bodies_return_422(api):
    """Kiểm tra body sai schema (message rỗng, action lạ) → 422."""
    assert api.post("/api/v1/query", json={"message": ""}, headers=USER_ALL).status_code == 422
    assert _decide(api, "s-1", "ok").status_code == 422


# ---------------------------------------------------------------------------
# Validator của QueryResponse (src/models/schemas.py) — bảng status mục 3
# ---------------------------------------------------------------------------

_PLAN = {
    "question_id": "Q1",
    "periods": ["2026-10"],
    "summary": "Tóm tắt",
    "sub_queries": [{"domain": "car_sales", "source": "mysql", "metric": "valid_units_sold", "description": "Đếm xe"}],
}
_SOURCES = [{"domain": "car_sales", "table": "car_sales.orders", "sql": "SELECT 1"}]
_ROW = {"month": "2026-10", "region_code": "R01", "values": {"car_sales": {"metric": "m", "value": 1}}}
_RAW = {"car_sales": {"columns": ["month", "region_code", "v"], "rows": [["2026-10", "R01", 1]]}}


def _resp(status, plan=_PLAN, result=None, error=None):
    return {"session_id": "s", "status": status, "plan": plan, "result": result, "error": error}


def _err(code, **extra):
    return {"code": code, "message": "x", **extra}


def _result(rows, answer_text, raw=None):
    return {"rows": rows, "answer_text": answer_text, "sources": _SOURCES, "raw_by_domain": raw}


@pytest.mark.parametrize(
    "payload",
    [
        _resp("awaiting_approval"),
        _resp("unsupported", plan=None, error=_err("write_not_allowed")),
        _resp("forbidden", error=_err("forbidden", denied_domains=["ride_hailing"])),
        _resp("grain_error", result=_result([], None, _RAW), error=_err("grain_error")),
        _resp("raw_only", result=_result([_ROW], None, _RAW), error=_err("raw_only")),
    ],
    ids=["awaiting", "unsupported-write", "forbidden", "grain-error", "raw-only"],
)
def test_query_response_accepts_valid_status_payloads(payload):
    """Kiểm tra payload đúng bảng status của contract được chấp nhận."""
    QueryResponse.model_validate(payload)


@pytest.mark.parametrize(
    "payload",
    [
        _resp("awaiting_approval", plan=None),
        _resp("done"),
        _resp("awaiting_approval", error=_err("awaiting_approval")),
        _resp("forbidden"),
        _resp("forbidden", error=_err("write_not_allowed")),
        _resp("too_broad", error=_err("too_broad", denied_domains=["car_sales"])),
        _resp("grain_error", result=_result([_ROW], None, _RAW), error=_err("grain_error")),
        _resp("grain_error", result=_result([], "x", _RAW), error=_err("grain_error")),
        _resp("grain_error", result=_result([], None), error=_err("grain_error")),
        _resp("raw_only", result=_result([_ROW], "x", _RAW), error=_err("raw_only")),
        _resp(
            "awaiting_approval",
            plan={**_PLAN, "sub_queries": [{**_PLAN["sub_queries"][0], "sql": "SELECT 1"}]},
        ),
    ],
    ids=[
        "awaiting-thieu-plan",
        "done-thieu-result",
        "awaiting-co-error",
        "forbidden-thieu-error",
        "write-not-allowed-ngoai-unsupported",
        "denied-domains-ngoai-forbidden",
        "grain-error-co-rows",
        "grain-error-co-answer",
        "grain-error-thieu-raw",
        "raw-only-co-answer",
        "plan-lo-sql",
    ],
)
def test_query_response_rejects_invalid_status_payloads(payload):
    """Kiểm tra payload vi phạm bảng status / plan lộ SQL bị ValidationError."""
    with pytest.raises(ValidationError):
        QueryResponse.model_validate(payload)
