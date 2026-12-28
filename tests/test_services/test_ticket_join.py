"""Gửi lại câu còn đang ở Analyst → đúng ticket cũ, không có thẻ thứ hai (ticket_reuse.find_open, Khuê 2026-12-27)."""

import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest

from src.models.schemas import ClarificationAnswer, PlanDecision, TicketCreate
from src.services.db_connectors import ConnectorError
from src.services.pipeline_monitor import MONITOR
from src.services.ticket_errors import TicketNotFoundError
from tests.test_services.test_ticket_reuse import ASK, _new_sales, _sent
from tests.test_services.test_ticket_service_proposal import PROPOSAL_ANALYSIS, PROPOSAL_QUESTION
from tests.test_services.ticket_support import (
    ANA,
    APPROVE,
    CONFIRM,
    MATCH_AD_SPEND,
    MGR,
    MGR_2,
    PUBLISH,
    QUESTION,
    FakeConnector,
    FakePlanner,
    _proposal_service,
    _service,
    needs_clarification,
    ready,
    sales_result,
    too_broad,
    unsupported,
)

DB = FakeConnector
PROPOSAL_INTERPRETATION = "Ý bạn là: chi phí quảng cáo tháng 11/2026, không tính Email và TikTok?"
REJECT = PlanDecision(action="reject", revision=1, feedback="Trùng")


def _ids(service, viewer=ANA):
    return [view["ticket"]["ticket_id"] for view in json.loads(service.tickets_json(viewer))]


async def _answer(service, record, choice):
    return await service.clarify(record.ticket.ticket_id, ClarificationAnswer(choice=choice), MGR, DB())


async def test_sent_again_while_waiting_is_the_same_ticket_at_both_gates():
    MONITOR.reset()
    service = _service(ready())
    first = (await service.create(ASK, MGR, DB())).ticket.ticket_id
    typed = TicketCreate(question=f"  {QUESTION.upper()} ")
    assert (await service.create(typed, MGR, DB())).ticket.ticket_id == first
    await service.decide_plan(first, APPROVE, ANA, DB())
    again = await service.create(ASK, MGR, DB())

    assert (again.ticket.ticket_id, again.ticket.status) == (first, "awaiting_report_review")
    assert _ids(service) == [first] and len(service._planner.tickets) == 1
    assert MONITOR.snapshot()["reuse"] == {"joined_open": 2}
    await service.decide_report(first, PUBLISH, ANA)  # duyệt 1 lần là cả 2 lượt chat đều có báo cáo
    assert service.get(first, MGR).ticket.status == "published"


async def test_a_plan_that_is_too_broad_still_waits_for_the_analyst():
    service = _service(too_broad())
    first = await service.create(ASK, MGR, DB())
    assert (await service.create(ASK, MGR, DB())).ticket.ticket_id == first.ticket.ticket_id


async def test_two_sends_at_the_same_moment_make_one_ticket_and_one_planner_call():
    class Slow(FakePlanner):
        async def plan(self, ticket, **kwargs):
            await asyncio.sleep(0.05)
            return await super().plan(ticket, **kwargs)

    service = _service()
    service._planner = Slow(ready(), ready())
    one, two = await asyncio.gather(service.create(ASK, MGR, DB()), service.create(ASK, MGR, DB()))
    assert one.ticket.ticket_id == two.ticket.ticket_id
    assert len(_ids(service)) == len(service._planner.tickets) == 1


async def test_a_planner_error_on_the_first_send_does_not_block_the_second():
    service = _service(RuntimeError("LLM"), ready())
    with pytest.raises(RuntimeError):
        await service.create(ASK, MGR, DB())
    assert (await service.create(ASK, MGR, DB())).ticket.status == "awaiting_plan_approval"


async def test_the_same_button_joins_and_another_button_is_another_ticket():
    service = _service(needs_clarification(), ready(), needs_clarification(), needs_clarification(), ready())
    first = await _answer(service, await service.create(ASK, MGR, DB()), "Tháng 10/2026")

    second = await service.create(ASK, MGR, DB())  # chưa bấm nút: chưa biết có trùng không, app hỏi như thường
    assert second.ticket.status == "needs_clarification" and second.ticket.ticket_id != first.ticket.ticket_id
    joined = await _answer(service, second, "tháng 10/2026")
    assert joined.ticket.ticket_id == first.ticket.ticket_id and joined.clarifications == ["Tháng 10/2026"]
    assert _ids(service) == [first.ticket.ticket_id] and len(service._planner.tickets) == 3
    with pytest.raises(TicketNotFoundError):  # ticket chưa từng tới Analyst, bỏ đi để History không có dòng thừa
        service.get(second.ticket.ticket_id, MGR)

    other = await _answer(service, await service.create(ASK, MGR, DB()), "Tháng 9/2026")
    assert other.ticket.status == "awaiting_plan_approval" and len(_ids(service)) == 2


async def test_a_typed_answer_counts_as_the_button_it_names():
    service = _service(needs_clarification(), ready(), needs_clarification())
    pressed = await _answer(service, await service.create(ASK, MGR, DB()), "Tháng 10/2026")
    typed = await _answer(service, await service.create(ASK, MGR, DB()), "tháng 10 nhé")  # nút vừa đưa: "Tháng 10/2026"
    assert typed.ticket.ticket_id == pressed.ticket.ticket_id
    assert service._planner.tickets[1].question == f"{QUESTION}\nTháng 10/2026"


async def test_typing_yes_to_a_proposal_confirms_it_without_the_planner():
    service = _proposal_service(PROPOSAL_ANALYSIS, MATCH_AD_SPEND)  # hết câu trả lời LLM: gọi Planner lần nữa là lỗi
    asked = await service.create(TicketCreate(question=PROPOSAL_QUESTION), MGR, DB())
    done = await _answer(service, asked, "ừ đúng rồi")
    assert done.ticket.status == "awaiting_plan_approval"
    assert done.clarifications == [f"Xác nhận: {PROPOSAL_INTERPRETATION}"]


async def test_a_question_waiting_for_the_managers_own_answer_is_not_joined():
    service = _service(needs_clarification(), needs_clarification())
    await service.create(ASK, MGR, DB())
    await service.create(ASK, MGR, DB())
    assert len(_ids(service, MGR)) == 2


async def test_yes_to_the_same_proposal_joins_too():
    service = _proposal_service(PROPOSAL_ANALYSIS, MATCH_AD_SPEND, PROPOSAL_ANALYSIS, MATCH_AD_SPEND)
    ids = []
    for _ in range(2):
        asked = await service.create(TicketCreate(question=PROPOSAL_QUESTION), MGR, DB())
        assert asked.ticket.status == "needs_clarification"
        ids.append((await service.clarify(asked.ticket.ticket_id, CONFIRM, MGR, DB())).ticket.ticket_id)
    assert ids[0] == ids[1] and _ids(service) == [ids[0]]


@pytest.mark.parametrize(("again", "viewer"), [
    (ASK, MGR_2),
    (TicketCreate(question=QUESTION, priority="high"), MGR),  # gửi gấp thì không nằm im trong ticket thường
    (TicketCreate(question=QUESTION, period_hint="2026-10"), MGR),
    (TicketCreate(question=QUESTION, grain="week"), MGR),
    (TicketCreate(question=QUESTION + " Chỉ TikTok"), MGR),
])
async def test_anything_different_is_its_own_ticket(again, viewer):
    service = _service(ready(), ready())
    await service.create(ASK, MGR, DB())
    await service.create(again, viewer, DB())
    assert len(_ids(service)) == len(service._planner.tickets) == 2


async def test_a_ticket_the_analyst_is_done_with_is_not_joined():
    service = _service(ready(), ready(), unsupported(), ready())
    first = (await service.create(ASK, MGR, DB())).ticket.ticket_id
    await service.decide_plan(first, REJECT, ANA, DB())
    second = (await service.create(ASK, MGR, DB())).ticket.ticket_id
    broken = DB({"marketing": ConnectorError("timeout"), "sales": sales_result()})
    assert (await service.decide_plan(second, APPROVE, ANA, broken)).ticket.status == "failed"
    assert (await service.create(ASK, MGR, DB())).ticket.status == "unsupported"
    assert (await service.create(ASK, MGR, DB())).ticket.status == "awaiting_plan_approval"
    assert len(_ids(service)) == 4


@pytest.mark.parametrize(("hours", "tickets"), [(8, 1), (9, 2)])
async def test_this_month_is_the_same_question_only_on_the_same_day_in_vietnam(hours, tickets):
    """Ticket đầu lúc 15:00 giờ Việt Nam: tới 23:00 vẫn là hôm đó, 00:00 là hôm sau (theo giờ UTC thì vẫn cùng ngày)."""
    service = _service(ready(), ready())
    start = datetime(2026, 11, 21, 8, 0, tzinfo=UTC)
    question = TicketCreate(question="Chi phí tháng này")
    service._now = lambda: start
    await service.create(question, MGR, DB())
    service._now = lambda: start + timedelta(hours=hours)
    await service.create(question, MGR, DB())
    assert len(_ids(service)) == tickets


async def test_new_numbers_already_at_gate_2_are_not_sent_there_twice():
    service = _service(ready())
    await _sent(service)
    connector = DB({"marketing": DB().results["marketing"], "sales": _new_sales()})
    waiting = await service.create(ASK, MGR, connector)
    assert waiting.ticket.status == "awaiting_report_review"
    assert (await service.create(ASK, MGR, connector)).ticket.ticket_id == waiting.ticket.ticket_id
    assert len(_ids(service)) == 2


async def test_an_approved_answer_with_the_same_numbers_beats_waiting():
    """2 thẻ y hệt có từ trước, 1 thẻ đã duyệt: trả báo cáo ngay, không bắt chờ thẻ còn lại."""
    service = _service(ready(), ready())
    # Không có connector = không nhập: 2 ticket y hệt, như ticket tạo trước bản này.
    left, done = await service.create(ASK, MGR), await service.create(ASK, MGR)
    await service.decide_plan(done.ticket.ticket_id, APPROVE, ANA, DB())
    await service.decide_report(done.ticket.ticket_id, PUBLISH, ANA)
    assert left.ticket.status == "awaiting_plan_approval"
    assert (await service.create(ASK, MGR, DB())).ticket.status == "published"


async def test_flag_off_means_two_tickets(monkeypatch):
    monkeypatch.setenv("REUSE_APPROVED", "0")
    service = _service(ready(), ready())
    await service.create(ASK, MGR, DB())
    await service.create(ASK, MGR, DB())
    assert len(_ids(service)) == 2
