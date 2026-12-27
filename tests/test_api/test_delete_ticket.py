"""DELETE /tickets/{id}: Manager xoá ticket của mình; mất khỏi mọi danh sách, quyền giữ như khi đọc."""

import asyncio

import pytest

from src.api import routes
from src.models.schemas import ClarificationAnswer, TicketCreate
from src.services.ticket_errors import TicketNotFoundError
from tests.test_api.http_support import ANALYST, MANAGER, QUESTION, _approve_gate1, _create, _url
from tests.test_services.ticket_support import MGR, _service, needs_clarification, ready

# Fixture `api`, `llm`, `real_llm_env` ở tests/test_api/conftest.py.
http = pytest.mark.usefixtures("real_llm_env")
MANAGER_2 = {"X-Role": "manager", "X-User": "mgr_02"}


def _listed(api, headers):
    return [view["ticket"]["ticket_id"] for view in api.get("/api/v1/tickets", headers=headers).json()]


@http
def test_owner_deletes_ticket_for_everyone(api, llm):
    kept, gone = _create(api), _create(api, {"question": QUESTION, "priority": "high"})  # câu y hệt sẽ nhập vào ticket đầu
    response = api.delete(_url(gone), headers=MANAGER)
    assert (response.status_code, response.content) == (204, b"")
    assert _listed(api, MANAGER) == [kept]
    assert _listed(api, ANALYST) == [kept]
    assert api.get(_url(gone), headers=MANAGER).status_code == 404
    assert api.delete(_url(gone), headers=MANAGER).status_code == 404  # xoá lần 2
    assert api.post(_url(gone, "/plan/decision"), json={"action": "approve", "revision": 1}, headers=ANALYST).status_code == 404


@http
def test_ticket_past_gate1_can_be_deleted(api, llm):
    ticket_id = _create(api)
    _approve_gate1(api, ticket_id)
    assert api.delete(_url(ticket_id), headers=MANAGER).status_code == 204
    assert _listed(api, ANALYST) == []


@http
def test_only_the_owner_can_delete(api, llm, monkeypatch):
    monkeypatch.setitem(routes.USERS, "mgr_02", routes.AuthUser("mgr_02", "manager", frozenset()))
    ticket_id = _create(api)
    assert api.delete(_url(ticket_id), headers=ANALYST).status_code == 403
    assert api.delete(_url(ticket_id), headers=MANAGER_2).status_code == 404  # không lộ là ticket có thật
    assert api.delete(_url(ticket_id)).status_code == 401
    assert _listed(api, MANAGER) == [ticket_id]


@http
def test_same_idempotency_key_after_delete_creates_a_new_ticket(api, llm):
    headers = {**MANAGER, "Idempotency-Key": "3f8a2c1e-5b7d-4e9f-a1c2-0d4e6f8a9b10"}
    first = api.post("/api/v1/tickets", json={"question": QUESTION}, headers=headers).json()["ticket"]["ticket_id"]
    api.delete(_url(first), headers=MANAGER)
    second = api.post("/api/v1/tickets", json={"question": QUESTION}, headers=headers)
    assert second.status_code == 200
    assert _listed(api, MANAGER) == [second.json()["ticket"]["ticket_id"]] != [first]


@pytest.mark.asyncio
async def test_delete_during_planner_run_does_not_bring_the_ticket_back():
    """Xoá lúc Planner đang trả lời hỏi lại: lượt save cuối của Planner không được ghi lại ticket đã xoá."""
    service = _service(needs_clarification(), ready())
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id
    started, release, plan = asyncio.Event(), asyncio.Event(), service._planner.plan

    async def slow_plan(*args, **kwargs):
        started.set()
        await release.wait()
        return await plan(*args, **kwargs)

    service._planner.plan = slow_plan
    clarifying = asyncio.create_task(service.clarify(ticket_id, ClarificationAnswer(choice="Tháng 10/2026"), MGR))
    await started.wait()
    deleting = asyncio.create_task(service.delete(ticket_id, MGR))
    await asyncio.sleep(0)
    release.set()
    await asyncio.gather(clarifying, deleting)
    assert service.store.get(ticket_id) is None
    with pytest.raises(TicketNotFoundError):
        await service.delete(ticket_id, MGR)
