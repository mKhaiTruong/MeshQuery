"""Test TicketService revise: Gate 1 revise plan + Gate 2 revise report."""


import pytest

from src.agents.plan_builder import PlanBuildError, PlanBuildResult
from src.models.schemas import (
    ClarificationAnswer,
    Error,
    OperationType,
    PlanDecision,
    PlannerStatus,
    QueryPlanStatus,
    ReportDecision,
    TicketCreate,
)
from src.services.db_connectors import ConnectorError
from src.services.report_generator import InvalidEvidenceError
from src.services.report_regeneration import ReportRegenerationError, ReportRegenerationResult
from src.services.revise_examples import revise_examples
from src.services.ticket_service import (
    LOCKED_SUMMARY_MESSAGE,
    LOCKED_SUMMARY_OPS,
    REPORT_REVISE_SUGGESTIONS,
    PlanRevisionError,
    ReportRevisionError,
    TicketConflictError,
)
from tests.test_services.ticket_support import (
    ANA,
    APPROVE,
    BINDINGS,
    MGR,
    PUBLISH,
    QUESTION,
    REVISE,
    SUGGESTIONS,
    FakeConnector,
    FakeReviser,
    _at_gate2,
    _plan,
    _service,
    mkt_result,
    needs_clarification,
    ready,
    regenerated,
    too_broad,
    unsupported,
)

# ----- revise -----


def ready_v2():
    return PlanBuildResult(status=PlannerStatus.READY, plan=_plan(revision=2), bindings=BINDINGS)


async def test_gate1_revise_ready_supersedes_old_plan():
    """Kiểm tra revise ready: Planner nhận feedback + revision 2, plan cũ superseded, chỉ duyệt được revision mới."""
    service, connector = _service(ready(), ready_v2()), FakeConnector()
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    record = await service.decide_plan(ticket_id, REVISE, ANA, connector)
    assert service._planner.revisions == [("Chỉ lấy kênh tiktok", 1, 2)]
    assert service._planner.tickets[-1].question == QUESTION
    assert (record.ticket.status, record.plan.revision, record.error) == ("awaiting_plan_approval", 2, None)
    assert [(p.revision, p.status) for p in record.plan_history] == [(1, QueryPlanStatus.SUPERSEDED)]
    assert connector.calls == []  # revise không chạy query

    with pytest.raises(TicketConflictError):  # UI cầm revision cũ → phải tải lại
        await service.decide_plan(ticket_id, APPROVE, ANA, connector)
    record = await service.decide_plan(ticket_id, PlanDecision(action="approve", revision=2), ANA, connector)
    assert record.ticket.status == "awaiting_report_review"


async def test_gate1_revise_too_broad_returns_to_gate1_with_error():
    """Kiểm tra revise ra too_broad: vẫn là revision mới chờ Gate 1, kèm error too_broad, approve bị chặn."""
    service = _service(ready(), too_broad(revision=2))
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    record = await service.decide_plan(ticket_id, REVISE, ANA, FakeConnector())
    assert (record.ticket.status, record.plan.revision, record.plan.status) == (
        "awaiting_plan_approval", 2, QueryPlanStatus.TOO_BROAD,
    )
    assert record.error.code == "too_broad"
    assert record.plan_history[0].status == QueryPlanStatus.SUPERSEDED
    with pytest.raises(TicketConflictError):
        await service.decide_plan(ticket_id, PlanDecision(action="approve", revision=2), ANA, FakeConnector())


async def test_gate1_revise_from_failed_clears_old_run():
    """Kiểm tra revise khi ticket failed (source_error): về Gate 1, xóa error + kết quả chạy của plan cũ."""
    service = _service(ready(), ready_v2())
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id
    failing = FakeConnector({"marketing": mkt_result(), "sales": ConnectorError("timeout")})
    assert (await service.decide_plan(ticket_id, APPROVE, ANA, failing)).ticket.status == "failed"

    record = await service.decide_plan(ticket_id, REVISE, ANA, FakeConnector())
    assert (record.ticket.status, record.plan.revision, record.error) == ("awaiting_plan_approval", 2, None)
    assert (record.domain_results, record.draft_report) == ([], None)
    assert record.plan_history[0].status == QueryPlanStatus.SUPERSEDED  # plan approved cũ → superseded


@pytest.mark.parametrize(
    ("outcome", "code", "planner_chips"),
    [(needs_clarification, "needs_clarification", SUGGESTIONS), (unsupported, "unsupported", [])],
)
async def test_gate1_revise_refused_keeps_current_plan(outcome, code, planner_chips):
    """Kiểm tra feedback mơ hồ / ngoài phạm vi → PlanRevisionError (route 422) kèm lý do + mẫu, ticket không đổi gì.

    Chip của Planner giữ trước, mẫu feedback theo sau; `unsupported` cũng có mẫu để UI hiện chip.
    """
    service = _service(ready(), outcome())
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id
    before = service.store[ticket_id]
    plan, ticket = before.plan, before.ticket

    with pytest.raises(PlanRevisionError) as exc:
        await service.decide_plan(ticket_id, REVISE, ANA, FakeConnector())
    assert (exc.value.error.code, exc.value.error.suggestions) == (code, [*planner_chips, *revise_examples(plan)])
    assert revise_examples(plan)

    record = service.store[ticket_id]
    assert (record.plan, record.ticket, record.error, record.plan_history) == (plan, ticket, None, [])
    assert record.bindings == BINDINGS  # vẫn approve được plan cũ
    record = await service.decide_plan(ticket_id, APPROVE, ANA, FakeConnector())
    assert record.ticket.status == "awaiting_report_review"


async def test_gate1_revise_planner_failure_keeps_current_plan():
    """Kiểm tra Planner lỗi kỹ thuật khi revise (route 500/502): exception bay ra, plan cũ giữ nguyên."""
    service = _service(ready(), PlanBuildError("template_missing"))
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    with pytest.raises(PlanBuildError):
        await service.decide_plan(ticket_id, REVISE, ANA, FakeConnector())
    record = service.store[ticket_id]
    assert (record.ticket.status, record.plan.revision, record.plan_history) == ("awaiting_plan_approval", 1, [])


async def test_gate1_revise_stale_revision_conflicts_before_planner():
    """Kiểm tra revise với revision lệch → 409, không gọi Planner."""
    service = _service(ready())
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    with pytest.raises(TicketConflictError):
        await service.decide_plan(
            ticket_id, PlanDecision(action="revise", revision=2, feedback="Chỉ lấy tiktok"), ANA, FakeConnector()
        )
    assert service._planner.revisions == []


# ----- Gate 2 revise -----

REVISE_REPORT = ReportDecision(action="revise", revision=1, feedback="Viết ngắn gọn hơn")


async def test_gate2_revise_ready_replaces_draft_with_next_report_revision():
    """Kiểm tra revise ready: draft mới revision 2 (plan_revision giữ nguyên), vẫn ở Gate 2, publish đúng draft mới."""
    reviser = FakeReviser(regenerated())
    service = _service(ready(), reviser=reviser)
    ticket_id = await _at_gate2(service)
    old = service.store[ticket_id].draft_report
    assert old.revision == 1

    record = await service.decide_report(ticket_id, REVISE_REPORT, ANA)
    assert reviser.calls == [(old.report_id, "Viết ngắn gọn hơn", 2, 1)]
    assert record.ticket.status == "awaiting_report_review"
    draft = service.view(record, ANA).draft_report
    assert (draft.report_id, draft.revision, draft.summary_text) == ("rp_r2", 2, "Lời trình bày lại")
    assert draft.evidence == old.evidence  # cùng số, chỉ đổi cách trình bày
    assert (record.plan.revision, record.plan_history) == (1, [])  # không đụng plan

    with pytest.raises(TicketConflictError):  # FE cầm draft cũ → phải tải lại
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, report_revision=1), ANA)
    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, report_revision=2), ANA)
    assert (record.published_report.report_id, record.published_report.summary_text) == ("rp_r2", "Lời trình bày lại")


async def test_gate2_report_revision_is_optional_and_stacks():
    """Kiểm tra không gửi report_revision thì bỏ qua check; revise lần 2 gọi reviser với revision 3 / current 2."""
    reviser = FakeReviser(regenerated("Lần 1"), regenerated("Lần 2"))
    service = _service(ready(), reviser=reviser)
    ticket_id = await _at_gate2(service)

    await service.decide_report(ticket_id, REVISE_REPORT, ANA)
    record = await service.decide_report(ticket_id, REVISE_REPORT, ANA)
    assert [call[2:] for call in reviser.calls] == [(2, 1), (3, 2)]
    assert (record.draft_report.revision, record.draft_report.summary_text) == (3, "Lần 2")
    record = await service.decide_report(ticket_id, PUBLISH, ANA)  # FE cũ không gửi report_revision
    assert record.published_report.summary_text == "Lần 2"


async def test_gate2_revise_needs_clarification_keeps_draft_with_chips():
    """Kiểm tra feedback mơ hồ → ReportRevisionError (422) kèm message của B + 3 chip cố định, draft không đổi."""
    vague = ReportRegenerationResult(status="needs_clarification", message="Nêu rõ cách trình bày cần chỉnh.")
    service = _service(ready(), reviser=FakeReviser(vague))
    ticket_id = await _at_gate2(service)
    before = service.store[ticket_id]
    draft, ticket = before.draft_report, before.ticket

    with pytest.raises(ReportRevisionError) as exc:
        await service.decide_report(ticket_id, REVISE_REPORT, ANA)
    error = exc.value.error
    assert (error.code, error.message, error.suggestions) == (
        "needs_clarification", "Nêu rõ cách trình bày cần chỉnh.", REPORT_REVISE_SUGGESTIONS,
    )
    record = service.store[ticket_id]
    assert (record.draft_report, record.ticket, record.error) == (draft, ticket, None)


async def test_gate2_revise_requires_replan_revises_plan_with_same_feedback():
    """Kiểm tra requires_replan → gọi Planner.revise cùng feedback: plan revision 2, về Gate 1, bỏ draft cũ."""
    replan = ReportRegenerationResult(status="requires_replan", message="Cần quay lại lập kế hoạch.")
    service = _service(ready(), ready_v2(), reviser=FakeReviser(replan))
    ticket_id = await _at_gate2(service)
    feedback = "Thêm kênh tiktok"

    record = await service.decide_report(ticket_id, ReportDecision(action="revise", revision=1, feedback=feedback), ANA)
    assert service._planner.revisions == [(feedback, 1, 2)]
    assert (record.ticket.status, record.plan.revision, record.error) == ("awaiting_plan_approval", 2, None)
    assert (record.draft_report, record.domain_results) == (None, [])
    assert [(p.revision, p.status) for p in record.plan_history] == [(1, QueryPlanStatus.SUPERSEDED)]

    record = await service.decide_plan(ticket_id, PlanDecision(action="approve", revision=2), ANA, FakeConnector())
    assert (record.ticket.status, record.draft_report.revision) == ("awaiting_report_review", 1)  # draft mới từ đầu


@pytest.mark.parametrize(("outcome", "code"), [(needs_clarification, "needs_clarification"), (unsupported, "unsupported")])
async def test_gate2_revise_requires_replan_refused_keeps_draft(outcome, code):
    """Kiểm tra requires_replan mà Planner không hiểu feedback → PlanRevisionError (422), vẫn ở Gate 2 với draft cũ."""
    replan = ReportRegenerationResult(status="requires_replan", message="Cần quay lại lập kế hoạch.")
    service = _service(ready(), outcome(), reviser=FakeReviser(replan))
    ticket_id = await _at_gate2(service)
    draft = service.store[ticket_id].draft_report

    with pytest.raises(PlanRevisionError) as exc:
        await service.decide_report(ticket_id, REVISE_REPORT, ANA)
    assert exc.value.error.code == code
    assert not set(revise_examples(service.store[ticket_id].plan)) & set(exc.value.error.suggestions or [])  # mẫu chỉ ở Gate 1
    record = service.store[ticket_id]
    assert (record.ticket.status, record.draft_report, record.plan.revision, record.plan_history) == (
        "awaiting_report_review", draft, 1, [],
    )


@pytest.mark.parametrize(
    ("failure", "raised"),
    [
        (ReportRegenerationError("feedback_classifier_failed"), ReportRegenerationError),  # route → 502
        (InvalidEvidenceError("Report regeneration requires usable evidence"), TicketConflictError),  # → 409
    ],
)
async def test_gate2_revise_failures_keep_draft(failure, raised):
    """Kiểm tra LLM lỗi / evidence không tạo lại được: exception đúng loại, draft + trạng thái không đổi."""
    service = _service(ready(), reviser=FakeReviser(failure))
    ticket_id = await _at_gate2(service)
    draft = service.store[ticket_id].draft_report

    with pytest.raises(raised):
        await service.decide_report(ticket_id, REVISE_REPORT, ANA)
    record = service.store[ticket_id]
    assert (record.ticket.status, record.draft_report) == ("awaiting_report_review", draft)


def _set_last_op(service, ticket_id, op):
    """Đổi op cuối của plan đang lưu (đủ để service nhận diện loại plan, không cần dựng plan thật)."""
    record = service.store[ticket_id]
    operations = [*record.plan.operations[:-1], record.plan.operations[-1].model_copy(update={"op": op})]
    record.plan = record.plan.model_copy(update={"operations": operations})
    service.store.save(record)


@pytest.mark.parametrize(
    ("last_op", "expect_uc03"),
    [(OperationType.FLAG_ROAS_GAP, True), (OperationType.QUERY_METRIC, False)],
    ids=["uc03", "metric"],
)
async def test_gate1_revise_refused_adds_low_ratio_example_only_for_uc03(last_op, expect_uc03):
    """Kiểm tra mẫu "Ngưỡng 80%" chỉ có khi plan là UC03 (flag_roas_gap), không trùng chip."""
    service = _service(ready(), needs_clarification())
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id
    _set_last_op(service, ticket_id, last_op)

    with pytest.raises(PlanRevisionError) as exc:
        await service.decide_plan(ticket_id, REVISE, ANA, FakeConnector())
    suggestions = exc.value.error.suggestions
    assert ("Ngưỡng 80%" in suggestions) is expect_uc03
    assert len(suggestions) == len(set(suggestions))  # UI dùng chip làm key


async def test_gate1_revise_keeps_planner_chip_without_duplicate():
    """Kiểm tra Planner đã gợi ý trùng 1 mẫu → chip chỉ xuất hiện 1 lần, ở vị trí của Planner."""
    error = Error(code="needs_clarification", message="Kênh nào?", suggestions=["Chỉ lấy TikTok", "Chỉ lấy Shopee"])
    service = _service(ready(), PlanBuildResult(status=PlannerStatus.NEEDS_CLARIFICATION, error=error))
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    with pytest.raises(PlanRevisionError) as exc:
        await service.decide_plan(ticket_id, REVISE, ANA, FakeConnector())
    examples = revise_examples(service.store[ticket_id].plan)
    assert "Chỉ lấy TikTok" in examples
    assert exc.value.error.suggestions == ["Chỉ lấy TikTok", "Chỉ lấy Shopee", *(x for x in examples if x != "Chỉ lấy TikTok")]


@pytest.mark.parametrize(
    ("last_op", "mentions_edited_summary"),
    [
        (OperationType.QUERY_METRIC, False),
        (OperationType.RANK_METRIC, False),
        (OperationType.FILTER_METRIC, False),
        (OperationType.TREND_ANALYSIS, False),
        (OperationType.FLAG_ROAS_GAP, True),
    ],
)
async def test_gate2_revise_not_regenerable_message_by_plan_type(last_op, mentions_edited_summary):
    """Kiểm tra 409 "không tạo lại được": 4 intent lời khóa chỉ gợi ý từ chối; UC03 vẫn gợi ý edited_summary."""
    failure = InvalidEvidenceError("Report regeneration requires usable evidence")
    service = _service(ready(), reviser=FakeReviser(failure))
    ticket_id = await _at_gate2(service)
    _set_last_op(service, ticket_id, last_op)

    with pytest.raises(TicketConflictError) as exc:
        await service.decide_report(ticket_id, REVISE_REPORT, ANA)
    message = str(exc.value)
    assert "không tạo lại được" in message and "từ chối" in message
    assert ("edited_summary" in message) is mentions_edited_summary


@pytest.mark.parametrize("last_op", sorted(LOCKED_SUMMARY_OPS))
@pytest.mark.parametrize("status", ["ready", "needs_clarification"])
async def test_gate2_rewording_a_locked_summary_keeps_the_draft(last_op, status):
    """Lỗi thật 2026-12-24: "Viết ngắn gọn hơn" thay lời đúng của báo cáo chỉ số bằng "chưa có dòng chiến dịch"."""
    wrong = "Bằng chứng hiện tại chưa có dòng chiến dịch đã đối soát."

    def reword(draft, revision):
        done = draft.model_copy(update={"summary_text": wrong}) if status == "ready" else None
        return ReportRegenerationResult(status=status, draft=done, revision=revision if done else None)

    service = _service(ready(), reviser=FakeReviser(reword))
    ticket_id = await _at_gate2(service)
    _set_last_op(service, ticket_id, last_op)
    draft = service.store[ticket_id].draft_report

    with pytest.raises(ReportRevisionError) as exc:
        await service.decide_report(ticket_id, REVISE_REPORT, ANA)
    assert exc.value.error.message == LOCKED_SUMMARY_MESSAGE
    assert not set(REPORT_REVISE_SUGGESTIONS) & set(exc.value.error.suggestions)  # chip viết lại không dùng được ở đây
    assert service.store[ticket_id].draft_report == draft


async def test_gate2_revise_stale_report_revision_conflicts_before_reviser():
    """Kiểm tra revise với report_revision lệch → 409, không gọi reviser."""
    reviser = FakeReviser()
    service = _service(ready(), reviser=reviser)
    ticket_id = await _at_gate2(service)

    with pytest.raises(TicketConflictError):
        await service.decide_report(
            ticket_id, ReportDecision(action="revise", revision=1, report_revision=2, feedback="Ngắn hơn"), ANA
        )
    assert reviser.calls == []


async def test_llm_report_reviser_stub_returns_old_draft():
    """Kiểm tra stub reviser: không gọi LLM, trả lại đúng draft cũ kèm revision mới."""
    from src.services.ticket_service import LlmReportReviser

    service = _service(ready(), reviser=LlmReportReviser(llm=None, stub=True))
    ticket_id = await _at_gate2(service)
    old = service.store[ticket_id].draft_report

    record = await service.decide_report(ticket_id, REVISE_REPORT, ANA)
    assert record.draft_report.revision == 2
    assert record.draft_report.model_dump(exclude={"revision"}) == old.model_dump(exclude={"revision"})


# ----- khung câu đã nhớ (question_frames, issue #4) -----


@pytest.mark.parametrize("action", ["revise", "reject", "approve"])
async def test_analyst_changing_or_refusing_a_plan_forgets_its_question_frame(monkeypatch, action):
    """Kiểm tra sửa / từ chối ở Gate 1 làm app quên cách hiểu câu đó; duyệt thì giữ. Khung khớp cả khi có câu trả lời làm rõ."""
    forgotten = []

    async def forget(ticket):
        forgotten.append(ticket.question)

    monkeypatch.setattr("src.services.ticket_service.forget_question", forget)
    service = _service(needs_clarification(), ready(), ready_v2())
    ticket_id = (await service.create(TicketCreate(question="chi phí tháng 10/2026"), MGR)).ticket.ticket_id
    await service.clarify(ticket_id, ClarificationAnswer(choice="Dùng chi phí quảng cáo."), MGR)
    decision = {"revise": REVISE, "approve": APPROVE, "reject": PlanDecision(action="reject", revision=1, feedback="Sai chỉ số")}[action]
    await service.decide_plan(ticket_id, decision, ANA, FakeConnector())
    assert forgotten == ([] if action == "approve" else ["chi phí tháng 10/2026\nDùng chi phí quảng cáo."])
