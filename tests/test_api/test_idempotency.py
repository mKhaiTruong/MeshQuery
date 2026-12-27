"""Idempotency-Key cho POST /tickets: gửi lại cùng key → 1 ticket, 1 lần Planner (LLM giả đếm lượt gọi)."""

import asyncio

import pytest

from src.services.idempotency import IdempotencyStore, check_key
from src.services.ticket_errors import InvalidTicketRequestError
from tests.test_api.http_support import MANAGER, QUESTION

# Fixture `api`, `llm`, `set_cap`, `real_llm_env` ở tests/test_api/conftest.py.
pytestmark = pytest.mark.usefixtures("real_llm_env")

KEY = "3f8a2c1e-5b7d-4e9f-a1c2-0d4e6f8a9b10"
BODY = {"question": QUESTION}


def _post(api, body=BODY, key=KEY, headers=MANAGER):
    return api.post("/api/v1/tickets", json=body, headers={**headers, **({"Idempotency-Key": key} if key else {})})


def _planner_calls(llm):
    return llm.calls.count("planner")


def _ticket_count(api):
    return len(api.get("/api/v1/tickets", headers=MANAGER).json())


def test_same_key_twice_returns_same_ticket_without_llm_call(api, llm):
    first = _post(api)
    assert first.status_code == 200
    calls = _planner_calls(llm)
    assert calls >= 1
    second = _post(api)
    assert second.status_code == 200
    assert second.json()["ticket"]["ticket_id"] == first.json()["ticket"]["ticket_id"]
    assert second.headers["Idempotent-Replayed"] == "true"
    assert "Idempotent-Replayed" not in first.headers
    assert _planner_calls(llm) == calls
    assert _ticket_count(api) == 1


def test_without_key_the_question_still_waiting_is_joined_not_replayed(api, llm):
    first = _post(api, key=None)
    calls = _planner_calls(llm)
    second = _post(api, key=None)
    assert second.json()["ticket"]["ticket_id"] == first.json()["ticket"]["ticket_id"]  # ticket_reuse.find_open
    assert "Idempotent-Replayed" not in second.headers
    assert _planner_calls(llm) == calls and _ticket_count(api) == 1


def test_same_key_different_body_is_422_and_creates_nothing(api, llm):
    assert _post(api).status_code == 200
    calls = _planner_calls(llm)
    response = _post(api, body={"question": QUESTION + " Chỉ kênh Facebook."})
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"
    assert _planner_calls(llm) == calls
    assert _ticket_count(api) == 1


@pytest.mark.parametrize("key", ["short", "x" * 129, "a/b/c/d/e/f/g", "a b c d e f g h"])
def test_malformed_key_is_422_before_any_llm_call(api, llm, key):
    response = _post(api, key=key)
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"
    assert _planner_calls(llm) == 0


def test_failed_attempt_is_not_remembered_so_retry_runs_again(api, llm, set_cap):
    set_cap(0)
    assert _post(api).status_code == 429  # hết LLM_DAILY_CAP → ticket không được lưu
    set_cap(10)
    retry = _post(api)
    assert retry.status_code == 200
    assert "Idempotent-Replayed" not in retry.headers
    assert _ticket_count(api) == 1


# ---- IdempotencyStore (không qua HTTP) ----


def test_concurrent_requests_with_same_key_create_once():
    store, created = IdempotencyStore(), []

    async def request(delay):
        async with store.slot("u", KEY, "fp") as slot:
            if slot.ticket_id is not None:
                return slot.ticket_id
            await asyncio.sleep(delay)  # Planner đang chạy: request thứ 2 phải chờ, không chạy song song
            created.append(f"t{len(created)}")
            store.remember(slot, created[-1], "fp")
            return created[-1]

    async def both():
        return await asyncio.gather(request(0.05), request(0))

    assert asyncio.run(both()) == ["t0", "t0"]
    assert created == ["t0"]


def test_key_is_scoped_per_user():
    store = IdempotencyStore()

    async def use(user):
        async with store.slot(user, KEY, "fp") as slot:
            seen = slot.ticket_id
            store.remember(slot, f"t-{user}", "fp")
            return seen

    assert asyncio.run(use("mgr_01")) is None
    assert asyncio.run(use("mgr_02")) is None  # cùng key, user khác → không thấy ticket của người kia
    assert asyncio.run(use("mgr_01")) == "t-mgr_01"


def test_slot_expires_after_ttl():
    now = [0.0]
    store = IdempotencyStore(ttl_seconds=10, clock=lambda: now[0])

    async def use():
        async with store.slot("u", KEY, "fp") as slot:
            seen = slot.ticket_id
            store.remember(slot, "t1", "fp")
            return seen

    assert asyncio.run(use()) is None
    now[0] = 9
    assert asyncio.run(use()) == "t1"
    now[0] = 30
    assert asyncio.run(use()) is None


def test_store_is_bounded():
    now = [0.0]
    store = IdempotencyStore(max_slots=3, clock=lambda: now[0])

    async def fill():
        for i in range(10):
            now[0] = i
            async with store.slot("u", f"key-{i:05d}", "fp") as slot:
                store.remember(slot, f"t{i}", "fp")

    asyncio.run(fill())
    assert len(store) == 3


@pytest.mark.parametrize("key", [KEY, "abc12345", "order:2026-12-21.1"])
def test_check_key_accepts_uuid_like_keys(key):
    assert check_key(key) == key


def test_check_key_rejects_garbage():
    with pytest.raises(InvalidTicketRequestError):
        check_key("bad key!")
