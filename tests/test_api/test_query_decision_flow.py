"""Integration test luồng HITL: POST /query → POST /decision với SessionStore thật (in-memory).

Chạy thật: app FastAPI + routes + schemas + SessionStore. Thay thế: chỉ đổi store dùng chung
thành store mới mỗi test (dependency_overrides) để test không dính session của nhau.
"""

import asyncio

import pytest
from fastapi.testclient import TestClient

from src.api import routes
from src.api.routes import get_session_store
from src.main import app
from src.services.session_store import SessionNotFoundError, SessionStore

Q1_BODY = {"message": "Tháng 10/2026, theo từng region_code: số xe bán hợp lệ và số chuyến gọi xe hoàn tất?"}
ALL = {"X-Role": "user", "X-User": "demo_all"}
CAR = {"X-Role": "user", "X-User": "demo_car"}
OTHER_ALL = {"X-Role": "user", "X-User": "demo_all_2"}


@pytest.fixture
def store():
    """Tạo SessionStore rỗng, gắn vào app thay store dùng chung trong suốt 1 test."""
    fresh = SessionStore()
    app.dependency_overrides[get_session_store] = lambda: fresh
    yield fresh
    app.dependency_overrides.pop(get_session_store, None)


@pytest.fixture
def api(store):
    """Tạo TestClient đồng bộ chạy trên app đã gắn `store` của test."""
    return TestClient(app)


@pytest.fixture
def second_full_user(monkeypatch):
    """Thêm user mock thứ 2 có đủ quyền 2 domain (để tới được bước store của user khác)."""
    monkeypatch.setitem(routes.MOCK_USERS, "demo_all_2", {"car_sales", "ride_hailing"})


def ask(api, headers=ALL, session_id=None):
    """Gọi POST /query với câu hỏi Q1.

    Args:
        api: TestClient.
        headers: Header X-Role / X-User.
        session_id: Gửi kèm nếu muốn hỏi tiếp cùng session.

    Returns:
        Response của /query.
    """
    body = {**Q1_BODY, "session_id": session_id} if session_id else Q1_BODY
    return api.post("/api/v1/query", json=body, headers=headers)


def decide(api, session_id, action, headers=ALL):
    """Gọi POST /query/{session_id}/decision.

    Returns:
        Response của /decision.
    """
    return api.post(f"/api/v1/query/{session_id}/decision", json={"action": action}, headers=headers)


def stored(store, session_id):
    """Đọc record trong store (None nếu không có) để assert trạng thái phía server."""
    try:
        return asyncio.run(store.get(session_id))
    except SessionNotFoundError:
        return None


# --- normal -----------------------------------------------------------------


def test_query_then_approve_stores_and_decides_session(api, store):
    # Luồng chuẩn: /query lưu session chờ duyệt → approve → done, store ghi decided/approve
    first = ask(api)
    assert first.status_code == 200
    sid = first.json()["session_id"]
    assert first.json()["status"] == "awaiting_approval"
    record = stored(store, sid)
    assert (record.user, record.status, record.decision) == ("demo_all", "awaiting_approval", None)

    done = decide(api, sid, "approve")
    assert done.status_code == 200
    body = done.json()
    assert body["status"] == "done"
    assert body["session_id"] == sid
    assert body["plan"] == first.json()["plan"]
    assert [r["region_code"] for r in body["result"]["rows"]] == ["R01", "R02"]
    record = stored(store, sid)
    assert (record.status, record.decision) == ("decided", "approve")


def test_query_then_reject_blocks_later_approve(api, store):
    # Reject → rejected (không result); approve sau đó → 409, store vẫn giữ quyết định reject
    sid = ask(api).json()["session_id"]
    rejected = decide(api, sid, "reject")
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["result"] is None

    late = decide(api, sid, "approve")
    assert late.status_code == 409
    assert stored(store, sid).decision == "reject"


def test_follow_up_question_in_same_session_after_decided(api, store):
    # Hỏi tiếp cùng session sau khi đã approve → plan mới chờ duyệt, approve lại được
    sid = ask(api, session_id="conv-1").json()["session_id"]
    assert decide(api, sid, "approve").json()["status"] == "done"

    again = ask(api, session_id="conv-1")
    assert again.status_code == 200
    assert again.json()["status"] == "awaiting_approval"
    assert stored(store, "conv-1").status == "awaiting_approval"
    assert decide(api, "conv-1", "approve").json()["status"] == "done"


# --- edge -------------------------------------------------------------------


def test_query_without_session_id_creates_distinct_sessions(api, store):
    # Không gửi session_id → mỗi /query 1 session mới, độc lập nhau
    a = ask(api).json()["session_id"]
    b = ask(api).json()["session_id"]
    assert a != b
    assert decide(api, a, "approve").json()["status"] == "done"
    assert stored(store, b).status == "awaiting_approval"


def test_edit_returns_501_and_leaves_session_waiting(api, store):
    # edit → 501 trước khi đụng store; session vẫn chờ duyệt, approve tiếp được
    sid = ask(api).json()["session_id"]
    assert decide(api, sid, "edit").status_code == 501
    assert stored(store, sid).status == "awaiting_approval"
    assert decide(api, sid, "approve").json()["status"] == "done"


async def test_concurrent_double_approve_over_http_only_one_done(client, store):
    # 2 Approve cùng lúc qua HTTP (cùng event loop như uvicorn) → 1 done + 1 409
    first = await client.post("/api/v1/query", json=Q1_BODY, headers=ALL)
    sid = first.json()["session_id"]
    url = f"/api/v1/query/{sid}/decision"
    responses = await asyncio.gather(
        client.post(url, json={"action": "approve"}, headers=ALL),
        client.post(url, json={"action": "approve"}, headers=ALL),
    )
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert [r.json()["status"] for r in responses if r.status_code == 200] == ["done"]


# --- failure ----------------------------------------------------------------


def test_decision_unknown_session_returns_404(api, store):
    # Session lạ → 404, store không sinh ra session nào
    resp = decide(api, "khong-ton-tai", "approve")
    assert resp.status_code == 404
    assert stored(store, "khong-ton-tai") is None


def test_decision_by_other_user_returns_404_and_owner_still_decides(api, store):
    # demo_car decide session của demo_all → 404 (không 403/409); session không đổi, chủ approve được
    sid = ask(api).json()["session_id"]
    for action in ("approve", "reject"):
        assert decide(api, sid, action, headers=CAR).status_code == 404
    assert stored(store, sid).status == "awaiting_approval"
    assert decide(api, sid, "approve").json()["status"] == "done"


def test_decision_by_other_user_on_decided_session_is_404_not_409(api, store):
    # Session đã decided: chủ hỏi lại → 409, user khác hỏi → 404 (không lộ trạng thái)
    sid = ask(api).json()["session_id"]
    decide(api, sid, "approve")
    assert decide(api, sid, "approve").status_code == 409
    assert decide(api, sid, "approve", headers=CAR).status_code == 404


def test_approve_twice_returns_409_without_result(api, store):
    # Approve lần 2 → 409, body chỉ có detail (không trả result lần 2)
    sid = ask(api).json()["session_id"]
    assert decide(api, sid, "approve").status_code == 200
    second = decide(api, sid, "approve")
    assert second.status_code == 409
    assert set(second.json()) == {"detail"}


def test_query_again_while_waiting_returns_409_and_keeps_old_plan(api, store):
    # /query đè session đang chờ duyệt → 409; session cũ giữ nguyên, vẫn approve được
    sid = ask(api, session_id="s-wait").json()["session_id"]
    before = stored(store, sid)
    resp = ask(api, session_id="s-wait")
    assert resp.status_code == 409
    assert stored(store, sid) == before
    assert decide(api, sid, "approve").json()["status"] == "done"


@pytest.mark.usefixtures("second_full_user")
@pytest.mark.parametrize("decide_first", [False, True], ids=["dang-cho", "da-decided"])
def test_query_on_other_users_session_returns_409(api, store, decide_first):
    # User khác (đủ quyền) /query với session_id của demo_all → 409, session vẫn của demo_all
    sid = ask(api, session_id="s-owned").json()["session_id"]
    if decide_first:
        decide(api, sid, "approve")
    before = stored(store, sid)
    resp = ask(api, headers=OTHER_ALL, session_id="s-owned")
    assert resp.status_code == 409
    assert stored(store, sid) == before
    assert stored(store, sid).user == "demo_all"


def test_query_on_other_users_session_without_permission_is_forbidden_not_stored(api, store):
    # demo_car /query với session_id của demo_all → RBAC chặn trước (forbidden), store không bị đụng
    sid = ask(api, session_id="s-owned").json()["session_id"]
    before = stored(store, sid)
    resp = ask(api, headers=CAR, session_id="s-owned")
    assert resp.status_code == 200
    assert resp.json()["status"] == "forbidden"
    assert stored(store, sid) == before


def test_forbidden_plan_is_not_stored_so_decision_404(api, store):
    # demo_car hỏi Q1 → forbidden, không lưu session → /decision (ai gọi cũng vậy) ra 404
    resp = ask(api, headers=CAR, session_id="s-car")
    assert resp.json()["status"] == "forbidden"
    assert resp.json()["error"]["denied_domains"] == ["ride_hailing"]
    assert stored(store, "s-car") is None
    assert decide(api, "s-car", "approve", headers=CAR).status_code == 404
    assert decide(api, "s-car", "approve", headers=ALL).status_code == 404
