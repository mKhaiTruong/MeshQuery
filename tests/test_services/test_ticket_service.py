"""Test TicketService: luồng chính UC03, RBAC, 404 / 409, Gate 1, list, LlmPlanner stub, mọi đường ghi qua store.save.

Planner + connector là bản giả (không LLM, không DB); ReportBuilder dùng RawReportBuilder thật.
Bản giả dùng chung ở tests/test_services/ticket_support.py.
"""

import asyncio
import logging

import pytest

from src.agents.plan_builder import PlanBuildError, PlanBuildResult
from src.models.schemas import (
    ClarificationAnswer,
    Error,
    PlanDecision,
    PlannerStatus,
    QueryPlanStatus,
    ReportDecision,
    TicketCreate,
)
from src.services import ticket_service
from src.services.db_connectors import ConnectorError
from src.services.executor import ForbiddenDomainsError
from src.services.report_regeneration import ReportRegenerationResult
from src.services.ticket_service import (
    InvalidTicketRequestError,
    PlanRevisionError,
    ReportRevisionError,
    TicketConflictError,
    TicketNotFoundError,
)
from tests.test_services.ticket_support import (
    ANA,
    ANA_MKT,
    APPROVE,
    BINDINGS,
    MGR,
    MGR_2,
    PUBLISH,
    QUESTION,
    REVISE,
    SUGGESTIONS,
    CountingRepository,
    FakeConnector,
    FakeReviser,
    _at_gate2,
    _service,
    mkt_result,
    needs_clarification,
    ready,
    regenerated,
    sales_result,
    too_broad,
)

# ----- luồng chính UC03 -----


async def test_uc03_happy_path_end_to_end():
    """Kiểm tra trọn luồng: tạo → Gate 1 approve chạy query → DraftReport → Gate 2 approve → Manager đọc."""
    service, connector = _service(ready()), FakeConnector()

    record = await service.create(TicketCreate(question=QUESTION, priority="high", period_hint="2026-10"), MGR)
    ticket_id = record.ticket.ticket_id
    assert record.ticket.status == "awaiting_plan_approval"
    assert (record.ticket.priority, record.ticket.grain, record.ticket.period_hint) == ("high", "month", "2026-10")
    assert service._planner.tickets[0].period_hint == "2026-10"  # Planner nhận đủ field từ TicketCreate
    assert service.view(record, MGR).plan is None  # Manager không thấy plan / SQL
    assert service.get_plan(ticket_id, ANA).revision == 1

    record = await service.decide_plan(ticket_id, APPROVE, ANA, connector)
    assert record.ticket.status == "awaiting_report_review"
    assert record.plan.status == QueryPlanStatus.APPROVED
    assert connector.calls == [("marketing", BINDINGS["q_mkt_1"]), ("sales", BINDINGS["q_sales_1"])]
    draft = service.view(record, ANA).draft_report
    assert [r.rows for r in draft.evidence.domain_results] == [[["2026-10", "tt_3007", 100, 650]], [["2026-10", "tt_3007", 260]]]
    assert draft.evidence.rows == []  # chưa có aggregator → không có ROAS nào
    assert service.view(record, MGR).draft_report is None

    record = await service.decide_report(ticket_id, PUBLISH, ANA)
    manager_view = service.view(service.get(ticket_id, MGR), MGR)
    assert manager_view.ticket.status == "published"
    published = manager_view.published_report
    assert published.report_id == "rp_1"
    assert published.summary_text == draft.summary_text
    assert published.rows == []
    assert published.metric_table is None  # plan UC03 không có bảng metric
    assert [s.domain for s in published.sources] == ["marketing", "sales"]
    assert published.approved_by == "ana_all"
    assert published.published_at > record.ticket.created_at
    assert (manager_view.plan, manager_view.draft_report) == (None, None)
    assert service.view(record, ANA).draft_report is None  # draft chỉ hiện ở Gate 2


async def test_clarification_reruns_planner_with_joined_question():
    """Kiểm tra mơ hồ → Manager chọn chip → Planner chạy lại với câu gốc + lựa chọn → có plan."""
    service = _service(needs_clarification(), ready())
    record = await service.create(TicketCreate(question="ROAS dạo này thế nào?", grain="month"), MGR)
    assert record.ticket.status == "needs_clarification"
    assert record.error.suggestions == SUGGESTIONS

    record = await service.clarify(record.ticket.ticket_id, ClarificationAnswer(choice="Tháng 10/2026"), MGR)

    assert record.ticket.status == "awaiting_plan_approval"
    assert record.error is None and record.plan is not None
    assert record.ticket.question == "ROAS dạo này thế nào?"  # câu Manager gõ giữ nguyên
    assert service._planner.tickets[1].question == "ROAS dạo này thế nào?\nTháng 10/2026"
    assert service._planner.tickets[1].grain == "month"


async def test_clarification_still_vague_keeps_all_choices():
    """Kiểm tra vẫn mơ hồ → lần làm rõ thứ 2 ghép cả 2 lựa chọn trước đó."""
    service = _service(needs_clarification(), needs_clarification(), ready())
    ticket_id = (await service.create(TicketCreate(question="ROAS?"), MGR)).ticket.ticket_id

    await service.clarify(ticket_id, ClarificationAnswer(choice="Tháng 10/2026"), MGR)
    await service.clarify(ticket_id, ClarificationAnswer(choice="Tháng 9/2026"), MGR)

    assert service._planner.tickets[2].question == "ROAS?\nTháng 10/2026\nTháng 9/2026"


async def test_clarification_accepts_free_text_outside_suggestions():
    """Kiểm tra Manager tự gõ câu trả lời (không thuộc chip) → Planner chạy lại với câu gốc + câu gõ."""
    service = _service(needs_clarification(), ready())
    ticket_id = (await service.create(TicketCreate(question="ROAS dạo này thế nào?"), MGR)).ticket.ticket_id
    free_text = "Tuần 43 năm 2026, chỉ kênh Facebook"
    assert free_text not in SUGGESTIONS

    record = await service.clarify(ticket_id, ClarificationAnswer(choice=free_text), MGR)

    assert record.ticket.status == "awaiting_plan_approval"
    assert service._planner.tickets[1].question == f"ROAS dạo này thế nào?\n{free_text}"


async def test_clarification_errors():
    """Kiểm tra câu ghép quá dài → 422, manager khác → 404, ticket không cần làm rõ → 409."""
    service = _service(needs_clarification(), ready())
    vague = (await service.create(TicketCreate(question="ROAS?"), MGR)).ticket.ticket_id
    clear = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    with pytest.raises(InvalidTicketRequestError):  # "ROAS?" + "\n" + 2000 ký tự > 2000
        await service.clarify(vague, ClarificationAnswer(choice="x" * 2000), MGR)
    with pytest.raises(TicketNotFoundError):
        await service.clarify(vague, ClarificationAnswer(choice="Tháng 10/2026"), MGR_2)
    with pytest.raises(TicketConflictError):
        await service.clarify(clear, ClarificationAnswer(choice="Tháng 10/2026"), MGR)
    assert service.store[vague].ticket.status == "needs_clarification"


async def test_gate_decisions_log_event_without_user_content(caplog):
    """Kiểm tra Gate 1 revise + reject ghi log sự kiện (id, role, action, status) và không lộ câu hỏi / feedback."""
    service = _service(ready(), ready(revision=2))
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id
    secret_feedback = "Chỉ lấy TikTok, đừng cho ai biết doanh thu 999 tỷ"

    with caplog.at_level(logging.INFO, logger="ai20k"):
        for action, revision in (("revise", 1), ("reject", 2)):
            decision = PlanDecision(action=action, revision=revision, feedback=secret_feedback)
            await service.decide_plan(ticket_id, decision, ANA, FakeConnector())

    messages = [record.getMessage() for record in caplog.records]
    assert f"gate1 decision id={ticket_id} by=ana_all role=analyst action=revise status=awaiting_plan_approval" in messages
    assert f"gate1 decision id={ticket_id} by=ana_all role=analyst action=reject status=rejected" in messages
    # Bỏ mã ticket trước khi soi: uuid ngẫu nhiên có lúc chứa "999" (CI đỏ oan 2026-12-27).
    assert not any(secret_feedback in m or QUESTION in m or "999" in m for m in (m.replace(ticket_id, "") for m in messages))


async def test_view_exposes_clarifications_to_all_roles():
    """Kiểm tra câu làm rõ (theo thứ tự) hiện cho Manager, Analyst đủ quyền và Analyst thiếu domain."""
    service = _service(needs_clarification(), needs_clarification(), ready())
    ticket_id = (await service.create(TicketCreate(question="ROAS?"), MGR)).ticket.ticket_id
    assert service.view(service.get(ticket_id, MGR), MGR).clarifications == []

    await service.clarify(ticket_id, ClarificationAnswer(choice="Tháng 10/2026"), MGR)
    record = await service.clarify(ticket_id, ClarificationAnswer(choice="Chỉ kênh Facebook"), MGR)

    assert record.ticket.status == "awaiting_plan_approval"
    expected = ["Tháng 10/2026", "Chỉ kênh Facebook"]
    for viewer in (MGR, ANA, ANA_MKT):
        assert service.view(record, viewer).clarifications == expected
    assert service.view(record, ANA_MKT).plan is None  # thiếu domain: vẫn không lộ plan


async def test_fourth_clarification_conflicts_without_calling_planner():
    """Kiểm tra lượt làm rõ thứ 4 → 409 đúng message, Planner không bị gọi, ticket giữ nguyên."""
    service = _service(*(needs_clarification() for _ in range(1 + ticket_service.MAX_CLARIFICATIONS)))
    ticket_id = (await service.create(TicketCreate(question="ROAS?"), MGR)).ticket.ticket_id
    for i in range(ticket_service.MAX_CLARIFICATIONS):
        await service.clarify(ticket_id, ClarificationAnswer(choice=f"Lựa chọn {i}"), MGR)
    planner_calls = len(service._planner.tickets)

    with pytest.raises(TicketConflictError) as exc_info:
        await service.clarify(ticket_id, ClarificationAnswer(choice="Lựa chọn thứ 4"), MGR)

    assert exc_info.value.message == "Đã làm rõ 3 lần, hãy tạo ticket mới với câu hỏi đầy đủ"
    assert len(service._planner.tickets) == planner_calls == 4  # create + 3 lượt, lượt 4 không gọi
    record = service.store[ticket_id]
    assert record.clarifications == ["Lựa chọn 0", "Lựa chọn 1", "Lựa chọn 2"]
    assert record.ticket.status == "needs_clarification"


async def test_planner_failure_stores_nothing():
    """Kiểm tra Planner lỗi kỹ thuật → exception lan ra (route trả 500/502), store vẫn rỗng."""
    service = _service(PlanBuildError("invalid_plan_filters"))
    with pytest.raises(PlanBuildError):
        await service.create(TicketCreate(question=QUESTION), MGR)
    assert service.store == {}


async def test_unsupported_ticket_has_no_plan():
    """Kiểm tra unsupported: không có plan, GET /plan → 409."""
    unsupported = PlanBuildResult(status=PlannerStatus.UNSUPPORTED, error=Error(code="unsupported", message="Ngoài phạm vi"))
    service = _service(unsupported)
    record = await service.create(TicketCreate(question="Xóa bảng orders"), MGR)

    assert (record.ticket.status, record.plan, record.error.code) == ("unsupported", None, "unsupported")
    with pytest.raises(TicketConflictError):
        service.get_plan(record.ticket.ticket_id, ANA)


# ----- RBAC (mục 1 #15) -----


async def test_rbac_blocks_both_gates_without_changing_ticket():
    """Kiểm tra ana_mkt (thiếu sales) bị 403 ở /plan, Gate 1, Gate 2; ticket giữ trạng thái, không query DB."""
    service, connector = _service(ready()), FakeConnector()
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    with pytest.raises(ForbiddenDomainsError) as exc:
        service.get_plan(ticket_id, ANA_MKT)
    assert exc.value.denied_domains == ["sales"]
    with pytest.raises(ForbiddenDomainsError):
        await service.decide_plan(ticket_id, APPROVE, ANA_MKT, connector)
    assert connector.calls == []
    assert service.store[ticket_id].ticket.status == "awaiting_plan_approval"
    assert service.view(service.store[ticket_id], ANA_MKT).plan is None  # không lộ SQL qua GET /tickets

    await service.decide_plan(ticket_id, APPROVE, ANA, connector)
    with pytest.raises(ForbiddenDomainsError):
        await service.decide_report(ticket_id, PUBLISH, ANA_MKT)
    assert service.store[ticket_id].ticket.status == "awaiting_report_review"
    assert service.view(service.store[ticket_id], ANA_MKT).draft_report is None


async def test_rbac_checked_before_revision():
    """Kiểm tra Analyst thiếu quyền gửi revision sai vẫn nhận 403 (không dò được revision)."""
    service = _service(ready())
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id
    with pytest.raises(ForbiddenDomainsError):
        await service.decide_plan(ticket_id, PlanDecision(action="approve", revision=9), ANA_MKT, FakeConnector())


# ----- 404 / 409 -----


async def test_unknown_and_foreign_tickets_are_not_found():
    """Kiểm tra id lạ → 404 ở mọi thao tác; Manager khác xem ticket → 404."""
    service = _service(ready())
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    with pytest.raises(TicketNotFoundError):
        service.get(ticket_id, MGR_2)
    for call in (
        lambda: service.decide_plan("missing", APPROVE, ANA, FakeConnector()),
        lambda: service.decide_report("missing", PUBLISH, ANA),
    ):
        with pytest.raises(TicketNotFoundError):
            await call()
    with pytest.raises(TicketNotFoundError):
        service.get_plan("missing", ANA)


async def test_stale_revision_is_conflict_at_both_gates():
    """Kiểm tra revision lệch → 409 ở Gate 1 (không chạy query) và Gate 2 (không publish)."""
    service, connector = _service(ready()), FakeConnector()
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    with pytest.raises(TicketConflictError):
        await service.decide_plan(ticket_id, PlanDecision(action="approve", revision=2), ANA, connector)
    assert connector.calls == []

    await service.decide_plan(ticket_id, APPROVE, ANA, connector)
    with pytest.raises(TicketConflictError):
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=2), ANA)
    assert service.store[ticket_id].ticket.status == "awaiting_report_review"


async def test_gate_order_conflicts():
    """Kiểm tra Gate 2 trước khi có draft → 409; approve Gate 1 lần 2 → 409; publish 2 lần → 409."""
    service = _service(ready())
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    with pytest.raises(TicketConflictError):
        await service.decide_report(ticket_id, PUBLISH, ANA)
    await service.decide_plan(ticket_id, APPROVE, ANA, FakeConnector())
    with pytest.raises(TicketConflictError):
        await service.decide_plan(ticket_id, APPROVE, ANA, FakeConnector())
    await service.decide_report(ticket_id, PUBLISH, ANA)
    with pytest.raises(TicketConflictError):
        await service.decide_report(ticket_id, PUBLISH, ANA)


async def test_concurrent_approvals_run_queries_once():
    """Kiểm tra 2 Analyst approve cùng lúc: 1 lượt chạy, lượt sau 409, DB chỉ bị query 1 lần / domain."""
    service, connector = _service(ready()), FakeConnector()
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    outcomes = await asyncio.gather(
        service.decide_plan(ticket_id, APPROVE, ANA, connector),
        service.decide_plan(ticket_id, APPROVE, ANA, connector),
        return_exceptions=True,
    )

    assert sum(isinstance(o, TicketConflictError) for o in outcomes) == 1
    assert len(connector.calls) == 2


# ----- Gate 1: lỗi chạy, too_broad, biến thể, reject -----


async def test_source_error_fails_ticket_then_only_reject_allowed():
    """Kiểm tra 1 nguồn lỗi → failed + source_error, không có draft; approve lại → 409; reject → rejected."""
    service = _service(ready())
    connector = FakeConnector({"marketing": mkt_result(), "sales": ConnectorError("timeout")})
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    record = await service.decide_plan(ticket_id, APPROVE, ANA, connector)
    assert record.ticket.status == "failed"
    assert record.error.code == "source_error" and "Sales" in record.error.message
    assert record.draft_report is None
    assert "SELECT" not in service.view(record, MGR).error.message  # Manager không thấy SQL

    with pytest.raises(TicketConflictError):
        await service.decide_plan(ticket_id, APPROVE, ANA, connector)
    record = await service.decide_plan(ticket_id, PlanDecision(action="reject", revision=1, feedback="Nguồn lỗi"), ANA, connector)
    assert (record.ticket.status, record.ticket.feedback, record.error) == ("rejected", "Nguồn lỗi", None)


async def test_grain_mismatch_fails_ticket_with_grain_error():
    """Kiểm tra bảng thô lệch kỳ (GROUP BY sai grain) → failed + grain_error, không có draft."""
    service = _service(ready())
    connector = FakeConnector({"marketing": mkt_result(period="2026-W43"), "sales": sales_result()})
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    record = await service.decide_plan(ticket_id, APPROVE, ANA, connector)

    assert (record.ticket.status, record.error.code, record.draft_report) == ("failed", "grain_error", None)


async def test_too_broad_plan_cannot_be_approved():
    """Kiểm tra plan too_broad: ticket chờ Gate 1 kèm error too_broad; approve → 409, reject được."""
    service, connector = _service(too_broad()), FakeConnector()
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    assert (record.ticket.status, record.error.code) == ("awaiting_plan_approval", "too_broad")

    with pytest.raises(TicketConflictError):
        await service.decide_plan(record.ticket.ticket_id, APPROVE, ANA, connector)
    assert connector.calls == []
    record = await service.decide_plan(
        record.ticket.ticket_id, PlanDecision(action="reject", revision=1, feedback="Quá rộng"), ANA, connector,
    )
    assert record.plan.status == QueryPlanStatus.REJECTED


async def test_variant_plan_requires_every_variant_confirmed():
    """Kiểm tra plan có biến thể: thiếu confirmed_variants → 422; xác nhận đúng q_sales_1 → chạy."""
    service = _service(ready(status="awaiting_variant_approval", variant=True))
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    for confirmed in (None, [], ["q_mkt_1"], ["q_sales_1", "q_khac"]):
        with pytest.raises(InvalidTicketRequestError):
            await service.decide_plan(
                ticket_id, PlanDecision(action="approve", revision=1, confirmed_variants=confirmed), ANA, FakeConnector(),
            )
    record = await service.decide_plan(
        ticket_id, PlanDecision(action="approve", revision=1, confirmed_variants=["q_sales_1"]), ANA, FakeConnector(),
    )
    assert record.ticket.status == "awaiting_report_review"


async def test_confirming_variants_on_template_plan_is_invalid():
    """Kiểm tra gửi confirmed_variants cho plan không có biến thể → 422 (UI gửi nhầm plan)."""
    service = _service(ready())
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id
    with pytest.raises(InvalidTicketRequestError):
        await service.decide_plan(
            ticket_id, PlanDecision(action="approve", revision=1, confirmed_variants=["q_sales_1"]), ANA, FakeConnector(),
        )


async def test_gate1_reject_shows_feedback_to_manager():
    """Kiểm tra reject ở Gate 1 → rejected, Manager đọc được lý do ở ticket.feedback (ví dụ mục 7)."""
    service = _service(ready())
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id
    feedback = "Campaign Google chưa gắn UTM đủ, số chưa đáng tin."

    await service.decide_plan(ticket_id, PlanDecision(action="reject", revision=1, feedback=feedback), ANA, FakeConnector())

    view = service.view(service.get(ticket_id, MGR), MGR)
    assert (view.ticket.status, view.ticket.feedback, view.plan) == ("rejected", feedback, None)


# ----- list -----


async def test_list_newest_first_with_role_and_status_filter():
    """Kiểm tra list mới nhất trước; Manager chỉ thấy của mình; lọc status áp cùng quyền xem."""
    service = _service(ready(), needs_clarification(), ready())
    first = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id
    vague = (await service.create(TicketCreate(question="ROAS?"), MGR)).ticket.ticket_id
    other = (await service.create(TicketCreate(question=QUESTION), MGR_2)).ticket.ticket_id

    def ids(records):
        return [r.ticket.ticket_id for r in records]

    assert ids(service.list_tickets(ANA)) == [other, vague, first]
    assert ids(service.list_tickets(MGR)) == [vague, first]
    assert ids(service.list_tickets(MGR_2, "awaiting_plan_approval")) == [other]
    assert ids(service.list_tickets(ANA, "needs_clarification")) == [vague]


# ----- LlmPlanner + stub (bước 3b) -----


async def test_llm_planner_with_stub_builds_real_labeled_plan():
    """Kiểm tra stub LLM → build_query_plan thật (SQL mẫu, bindings) và summary có nhãn MOCK; không label thì giữ nguyên."""
    from src.agents.planner import PlannerTicket
    from src.services.llm import STUB_PLANNER_LABEL, stub_planner_llm
    from src.services.ticket_service import LlmPlanner

    ticket = PlannerTicket(question=QUESTION, period_hint="2026-10")
    labeled = await LlmPlanner(stub_planner_llm(), summary_label=STUB_PLANNER_LABEL).plan(ticket)
    plain = await LlmPlanner(stub_planner_llm()).plan(ticket)

    assert labeled.status == PlannerStatus.READY
    assert labeled.plan.summary == STUB_PLANNER_LABEL + plain.plan.summary
    assert not plain.plan.summary.startswith("[MOCK")
    assert {q.domain for q in labeled.plan.queries} == {"marketing", "sales"}
    assert set(labeled.bindings) == {q.query_id for q in labeled.plan.queries}


async def test_llm_planner_stub_revise_returns_old_plan_with_next_revision():
    """Kiểm tra stub_revise: bỏ qua LLM, trả lại plan cũ với revision + 1 và bindings mới khớp query."""
    from src.agents.planner import PlannerTicket
    from src.services.llm import STUB_PLANNER_LABEL, stub_planner_llm
    from src.services.ticket_service import LlmPlanner

    planner = LlmPlanner(stub_planner_llm(), summary_label=STUB_PLANNER_LABEL, stub_revise=True)
    ticket = PlannerTicket(question=QUESTION, period_hint="2026-10")
    first = await planner.plan(ticket)

    revised = await planner.revise(ticket, first.plan, "Feedback bất kỳ", revision=2)
    assert revised.status == PlannerStatus.READY
    assert revised.plan.revision == 2
    assert revised.plan.model_dump(exclude={"revision"}) == first.plan.model_dump(exclude={"revision"})
    assert revised.bindings == first.bindings


# ----- mọi đường ghi đi qua store.save -----


def _counting(*outcomes, reviser=None):
    service = _service(*outcomes, reviser=reviser)
    service.store = CountingRepository()
    return service


async def _saves_during(service, action):
    before = service.store.saves
    await action
    return service.store.saves - before


async def test_each_state_change_saves_exactly_once():
    """Kiểm tra create / clarify / Gate 1 (revise, approve) / Gate 2 (revise, requires_replan, approve, reject) mỗi thao tác save đúng 1 lần."""
    replan = ReportRegenerationResult(status="requires_replan", message="Cần quay lại lập kế hoạch.")
    service = _counting(
        needs_clarification(), ready(), ready(revision=2), ready(revision=3),
        reviser=FakeReviser(regenerated(), replan),
    )
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    ticket_id = record.ticket.ticket_id
    assert service.store.saves == 1
    assert await _saves_during(service, service.clarify(ticket_id, ClarificationAnswer(choice=SUGGESTIONS[0]), MGR)) == 1
    assert await _saves_during(service, service.decide_plan(ticket_id, REVISE, ANA, FakeConnector())) == 1
    approve_2 = PlanDecision(action="approve", revision=2)
    assert await _saves_during(service, service.decide_plan(ticket_id, approve_2, ANA, FakeConnector())) == 1
    revise_report = ReportDecision(action="revise", revision=2, feedback="Viết ngắn hơn")
    assert await _saves_during(service, service.decide_report(ticket_id, revise_report, ANA)) == 1
    replan_report = ReportDecision(action="revise", revision=2, feedback="Thêm tháng 9")
    assert await _saves_during(service, service.decide_report(ticket_id, replan_report, ANA)) == 1  # → Gate 1 rev 3
    assert service.store[ticket_id].plan.revision == 3

    reject_plan = PlanDecision(action="reject", revision=3, feedback="Không cần nữa")
    assert await _saves_during(service, service.decide_plan(ticket_id, reject_plan, ANA, FakeConnector())) == 1


@pytest.mark.parametrize("action", ["approve", "reject"])
async def test_gate2_approve_and_reject_save_once(action):
    """Kiểm tra Gate 2 publish / reject mỗi thao tác save đúng 1 lần."""
    service = _counting(ready())
    ticket_id = await _at_gate2(service)
    decision = PUBLISH if action == "approve" else ReportDecision(action="reject", revision=1, feedback="Thiếu kênh")
    assert await _saves_during(service, service.decide_report(ticket_id, decision, ANA)) == 1


async def test_failed_operations_never_save():
    """Kiểm tra mọi đường lỗi (Planner lỗi, câu làm rõ quá dài, lệch revision, revise bị từ chối, Gate 2 mơ hồ) save 0 lần."""
    vague = ReportRegenerationResult(status="needs_clarification", message="Nêu rõ cách trình bày cần chỉnh.")
    service = _counting(
        RuntimeError("planner down"), needs_clarification(), ready(), needs_clarification(),
        reviser=FakeReviser(vague),
    )
    with pytest.raises(RuntimeError):
        await service.create(TicketCreate(question=QUESTION), MGR)
    assert service.store.saves == 0 and service.store == {}

    record = await service.create(TicketCreate(question=QUESTION), MGR)
    ticket_id = record.ticket.ticket_id
    with pytest.raises(InvalidTicketRequestError):  # câu làm rõ ghép vượt 2000 ký tự
        await _saves_during(service, service.clarify(ticket_id, ClarificationAnswer(choice="x" * 2000), MGR))
    await service.clarify(ticket_id, ClarificationAnswer(choice=SUGGESTIONS[0]), MGR)
    saves = service.store.saves

    with pytest.raises(TicketConflictError):  # lệch revision
        await service.decide_plan(ticket_id, PlanDecision(action="approve", revision=9), ANA, FakeConnector())
    with pytest.raises(PlanRevisionError):  # Planner không hiểu feedback revise
        await service.decide_plan(ticket_id, REVISE, ANA, FakeConnector())
    await service.decide_plan(ticket_id, APPROVE, ANA, FakeConnector())
    saves += 1
    with pytest.raises(ReportRevisionError):  # feedback Gate 2 mơ hồ
        await service.decide_report(ticket_id, ReportDecision(action="revise", revision=1, feedback="Sửa đi"), ANA)
    with pytest.raises(TicketConflictError):  # lệch report_revision
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, report_revision=5), ANA)
    assert service.store.saves == saves
