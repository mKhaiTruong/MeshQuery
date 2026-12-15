"""Test TicketService #120: đề xuất 1 cách hiểu, [Đúng] (confirm), lý do bỏ proposal, 2 lượt /clarification đồng thời."""

import asyncio
import json
import logging
from unittest.mock import Mock

import pytest

from src.agents.plan_builder import PlanBuildError, PlanBuildResult
from src.models.schemas import (
    ClarificationAnswer,
    Error,
    PlannerStatus,
    TicketCreate,
)
from src.services import ticket_adapters
from src.services.ticket_service import (
    InMemoryTicketRepository,
    InvalidTicketRequestError,
    PlanRevisionError,
    TicketConflictError,
    TicketService,
)
from tests.test_services.ticket_support import (
    ANA,
    BINDINGS,
    CONFIRM,
    MATCH_AD_SPEND,
    MGR,
    QUESTION,
    REVISE,
    SUGGESTIONS,
    CountingRepository,
    FakeConnector,
    FakePlanner,
    _clock,
    _plan,
    _proposal_service,
    _scripted_llm,
    _service,
    needs_clarification,
    ready,
)

# ----- #120: đề xuất 1 cách hiểu khi guard không kiểm được phạm vi kênh -----

PROPOSAL_QUESTION = "Tổng chi phí quảng cáo tháng 11/2026, email với tiktok thì khỏi tính"
PROPOSAL_ANALYSIS = {
    "status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
    "filters": {"period_start": "2026-11-01", "period_end": "2026-12-01", "channels": None,
                "exclude_channels": ["email", "tiktok"]},
    "suggestions": [],
}
# Chip kênh mang giá trị (#127), có hay không proposal đều đủ chip; chip theo cách hiểu của LLM đứng đầu.
CHANNEL_SCOPE_CHIPS = ["Không tính TikTok và Email", "Chỉ lấy TikTok và Email", "Tất cả kênh"]


async def test_unverified_channel_scope_creates_proposal_with_pending_plan():
    """Kiểm tra đủ slot + verifier đồng ý → needs_clarification kèm proposal, plan nằm ở pending."""
    service = _proposal_service(PROPOSAL_ANALYSIS, MATCH_AD_SPEND)
    record = await service.create(TicketCreate(question=PROPOSAL_QUESTION), MGR)

    interpretation = "Ý bạn là: chi phí quảng cáo tháng 11/2026, không tính Email và TikTok?"
    assert record.ticket.status == "needs_clarification"
    assert (record.error.message, record.error.suggestions) == (interpretation, CHANNEL_SCOPE_CHIPS)
    assert record.error.proposal.interpretation == interpretation
    assert record.error.proposal.slots.model_dump() == {
        "metric": "ad_spend", "period": "2026-11", "channels": None, "exclude_channels": ["email", "tiktok"],
    }
    assert (record.plan, record.bindings) == (None, {})
    assert record.pending_plan.params.exclude_channels == ["email", "tiktok"]
    assert record.pending_plan.operations[-1].op == "query_metric"
    assert record.pending_bindings.keys() == {query.query_id for query in record.pending_plan.queries}


@pytest.mark.parametrize("viewer", [MGR, ANA])
async def test_pending_plan_never_reaches_view(viewer):
    """Kiểm tra pending_plan / pending_bindings không ra TicketView (cả Manager lẫn Analyst)."""
    service = _proposal_service(PROPOSAL_ANALYSIS, MATCH_AD_SPEND)
    record = await service.create(TicketCreate(question=PROPOSAL_QUESTION), MGR)

    view = service.view(record, viewer)
    body = view.model_dump_json()
    assert view.plan is None
    assert "pending" not in body
    assert view.error.proposal is not None  # proposal thì có, cho UI hiện 2 nút


async def test_verifier_rejection_keeps_old_clarification():
    """Kiểm tra verifier bác ứng viên → câu hỏi lại cũ, không proposal, không pending."""
    unclear = {"verdict": "unclear", "metric": None, "quote": None}
    service = _proposal_service(PROPOSAL_ANALYSIS, unclear)
    record = await service.create(TicketCreate(question=PROPOSAL_QUESTION), MGR)

    assert record.ticket.status == "needs_clarification"
    assert record.error.proposal is None
    assert record.error.suggestions == CHANNEL_SCOPE_CHIPS
    assert (record.pending_plan, record.pending_bindings) == (None, {})


async def test_builder_failure_keeps_old_clarification(monkeypatch):
    """Kiểm tra builder không dựng được plan cho ứng viên → câu hỏi lại cũ, không proposal."""
    real_build = ticket_adapters.build_query_plan

    def failing_build(analysis, **kwargs):
        if analysis.status == PlannerStatus.READY:
            raise PlanBuildError("invalid_plan_metrics")
        return real_build(analysis, **kwargs)

    monkeypatch.setattr(ticket_adapters, "build_query_plan", failing_build)
    service = _proposal_service(PROPOSAL_ANALYSIS, MATCH_AD_SPEND)
    record = await service.create(TicketCreate(question=PROPOSAL_QUESTION), MGR)

    assert record.ticket.status == "needs_clarification"
    assert record.error.proposal is None
    assert record.error.message == "Cần làm rõ yêu cầu phân tích."
    assert record.pending_plan is None


def _analysis_with(**filters):
    return {**PROPOSAL_ANALYSIS, "filters": {**PROPOSAL_ANALYSIS["filters"], **filters}}


async def test_unavailable_channel_beats_proposal():
    """Kiểm tra chặn cứng kênh ngoài dữ liệu (Zalo) thắng proposal: unsupported, không proposal, không pending."""
    question = "Tổng chi phí quảng cáo tháng 11/2026, zalo với tiktok thì khỏi tính"
    service = _proposal_service(_analysis_with(exclude_channels=["zalo", "tiktok"]), MATCH_AD_SPEND)
    record = await service.create(TicketCreate(question=question), MGR)

    assert record.ticket.status == "unsupported"
    assert record.error.code == "unsupported" and record.error.proposal is None
    assert (record.plan, record.pending_plan) == (None, None)


async def test_unmentioned_channel_beats_proposal():
    """Kiểm tra LLM điền kênh không có trong câu (facebook) → unmentioned_channel chặn trước, không bao giờ ra proposal.

    Lỗi validate → Planner retry; cả 2 lượt sai → PlannerError (502), ticket không được lưu.
    """
    from src.agents.planner import PlannerError

    invented = _analysis_with(exclude_channels=["email", "facebook"])
    service = _proposal_service(invented, invented, MATCH_AD_SPEND)

    with pytest.raises(PlannerError, match="invalid_planner_output"):
        await service.create(TicketCreate(question=PROPOSAL_QUESTION), MGR)
    assert len(service.store) == 0


async def test_too_broad_candidate_gets_no_proposal():
    """Kiểm tra ứng viên dựng ra plan too_broad → không proposal, không pending, giữ câu hỏi lại cũ."""
    from src.agents.plan_builder import QueryValidator
    from src.services.ticket_service import LlmPlanner

    validator = Mock(spec=QueryValidator)
    validator.estimate_rows.return_value = 10**9
    planner = LlmPlanner(_scripted_llm(PROPOSAL_ANALYSIS, MATCH_AD_SPEND), validator=validator, max_rows_scanned=1)
    service = TicketService(InMemoryTicketRepository(), planner, now=_clock())
    record = await service.create(TicketCreate(question=PROPOSAL_QUESTION), MGR)

    assert record.ticket.status == "needs_clarification"
    assert record.error.proposal is None
    assert record.error.suggestions == CHANNEL_SCOPE_CHIPS
    assert (record.plan, record.pending_plan) == (None, None)


@pytest.mark.parametrize(
    ("filters", "sentence"),
    [
        # LLM hiểu NGƯỢC chiều (lấy kênh bị phủ định): proposal ngược chiều nguy hiểm hơn hỏi lại → chỉ chip.
        ({"channels": ["email"], "exclude_channels": None}, None),
        ({"channels": None, "exclude_channels": ["email"]}, "Ý bạn là: chi phí quảng cáo tháng 11/2026, không tính Email?"),
    ],
    ids=["llm_nguoc_chieu", "llm_dung_chieu"],
)
async def test_unchecked_polarity_is_never_ready(filters, sentence):
    """Kiểm tra "đừng lấy email" (guard không đọc được chiều): không READY; chỉ cách hiểu đúng chiều ra proposal."""
    question = "Tổng chi phí quảng cáo tháng 11/2026, đừng lấy email"
    service = _proposal_service(_analysis_with(**filters), MATCH_AD_SPEND)
    record = await service.create(TicketCreate(question=question), MGR)

    assert record.ticket.status == "needs_clarification"
    assert record.plan is None
    if sentence is None:
        assert record.error.proposal is None and record.pending_plan is None
        assert "Không tính Email" in record.error.suggestions
        return
    assert record.error.message == record.error.proposal.interpretation == sentence
    assert record.pending_plan is not None


async def test_next_planner_result_clears_pending_plan():
    """Kiểm tra "Chat thêm" ra kết quả khác (READY) → _apply_plan xóa pending, plan thật vào Gate 1."""
    service = _proposal_service(PROPOSAL_ANALYSIS, MATCH_AD_SPEND, PROPOSAL_ANALYSIS, MATCH_AD_SPEND)
    record = await service.create(TicketCreate(question=PROPOSAL_QUESTION), MGR)
    assert record.pending_plan is not None

    choice = ClarificationAnswer(choice="Không tính email và tiktok")
    record = await service.clarify(record.ticket.ticket_id, choice, MGR)

    assert record.ticket.status == "awaiting_plan_approval"
    assert record.plan is not None and record.error is None
    assert (record.pending_plan, record.pending_bindings) == (None, {})


# ----- #120 bước 4: Manager bấm [Đúng] (confirm=true) -----


def proposing(interpretation="Ý bạn là: ROAS đối soát tháng 10/2026?"):
    """`PlanBuildResult` có đề xuất như `LlmPlanner._propose` trả (plan + bindings chờ xác nhận)."""
    slots = {"metric": "reconciled_roas", "period": "2026-10", "channels": None, "exclude_channels": None}
    error = Error(code="needs_clarification", message=interpretation, suggestions=SUGGESTIONS,
                  proposal={"interpretation": interpretation, "slots": slots})
    return PlanBuildResult(status=PlannerStatus.NEEDS_CLARIFICATION, plan=_plan(), error=error, bindings=BINDINGS)


async def test_confirm_moves_pending_plan_to_gate1_without_planner():
    """Kiểm tra [Đúng] → awaiting_plan_approval với đúng pending plan + bindings, không gọi lại Planner / LLM."""
    service = _proposal_service(PROPOSAL_ANALYSIS, MATCH_AD_SPEND)
    record = await service.create(TicketCreate(question=PROPOSAL_QUESTION), MGR)
    pending_plan, pending_bindings = record.pending_plan, record.pending_bindings
    interpretation = record.error.proposal.interpretation
    service._planner = FakePlanner()  # không còn outcome nào: gọi Planner là test vỡ

    record = await service.clarify(record.ticket.ticket_id, CONFIRM, MGR)

    assert record.ticket.status == "awaiting_plan_approval"
    assert (record.plan, record.bindings, record.error) == (pending_plan, pending_bindings, None)
    assert (record.pending_plan, record.pending_bindings) == (None, {})
    assert record.clarifications == [f"Xác nhận: {interpretation}"]
    assert service._planner.tickets == []


async def test_confirm_without_proposal_is_conflict_and_changes_nothing():
    """Kiểm tra [Đúng] khi ticket chỉ có chip (không proposal) → 409, ticket + clarifications không đổi."""
    service = _service(needs_clarification())
    record = await service.create(TicketCreate(question="ROAS?"), MGR)
    before = (record.ticket, record.error, list(record.clarifications))

    with pytest.raises(TicketConflictError, match="Không có đề xuất để xác nhận"):
        await service.clarify(record.ticket.ticket_id, CONFIRM, MGR)

    record = service.get(record.ticket.ticket_id, MGR)
    assert (record.ticket, record.error, record.clarifications) == before


async def test_last_clarification_turn_drops_unconfirmable_proposal():
    """Review PR #124 mục 4: lượt làm rõ thứ 3 ra proposal → bỏ proposal + pending (nút [Đúng] sẽ luôn 409).

    Trước khi sửa: UI hiện [Đúng] / [Chat thêm], bấm [Đúng] → 409 giới hạn, ticket kẹt với đề xuất không bấm được.
    """
    service = _service(needs_clarification(), needs_clarification(), needs_clarification(), proposing())
    ticket_id = (await service.create(TicketCreate(question="ROAS?"), MGR)).ticket.ticket_id
    for i in range(3):
        record = await service.clarify(ticket_id, ClarificationAnswer(choice=f"Lựa chọn {i}"), MGR)

    assert record.ticket.status == "needs_clarification"
    assert record.error.proposal is None
    assert (record.error.message, record.error.suggestions) == ("Cần làm rõ yêu cầu phân tích.", SUGGESTIONS)
    assert (record.pending_plan, record.pending_bindings) == (None, {})
    with pytest.raises(TicketConflictError, match="Đã làm rõ 3 lần"):  # giới hạn vẫn kiểm trước nhánh confirm
        await service.clarify(ticket_id, CONFIRM, MGR)


async def test_proposal_before_last_turn_is_kept():
    """Đối chứng mục 4: proposal ở lượt 2 (còn lượt) vẫn giữ và [Đúng] được."""
    service = _service(needs_clarification(), needs_clarification(), proposing())
    ticket_id = (await service.create(TicketCreate(question="ROAS?"), MGR)).ticket.ticket_id
    for i in range(2):
        record = await service.clarify(ticket_id, ClarificationAnswer(choice=f"Lựa chọn {i}"), MGR)
    assert record.error.proposal is not None and record.pending_plan is not None

    record = await service.clarify(ticket_id, CONFIRM, MGR)

    assert record.ticket.status == "awaiting_plan_approval" and len(record.clarifications) == 3


# ----- #120: lý do bỏ proposal phải đọc được trong log (planner_proposal_dropped reason=...) -----


def _dropped(caplog):
    """Return every ``planner_proposal_dropped`` log message captured so far.

    Args:
        caplog: pytest log capture fixture.

    Returns:
        Messages in emit order, e.g. ``["planner_proposal_dropped reason=build_too_broad"]``.
    """
    return [record.getMessage() for record in caplog.records if "planner_proposal_dropped" in record.getMessage()]


def _assert_no_proposal(record):
    """Assert the ticket kept the channel ask-back with value chips (#127): no proposal, nothing pending, no plan."""
    assert record.ticket.status == "needs_clarification"
    assert record.error.proposal is None
    assert record.error.suggestions == CHANNEL_SCOPE_CHIPS
    assert (record.plan, record.pending_plan, record.pending_bindings) == (None, None, {})


async def test_created_proposal_logs_no_drop_reason(caplog):
    # Đối chứng happy path: proposal dựng được → log planner_proposal_created, không có dòng dropped nào.
    caplog.set_level(logging.INFO)
    record = await _proposal_service(PROPOSAL_ANALYSIS, MATCH_AD_SPEND).create(
        TicketCreate(question=PROPOSAL_QUESTION), MGR,
    )

    assert record.pending_plan is not None
    assert "planner_proposal_created metric=ad_spend" in caplog.text
    assert _dropped(caplog) == []


@pytest.mark.parametrize(
    ("message", "detail"),
    [
        pytest.param("invalid_plan_metrics", "invalid_plan_metrics", id="ma_loi_noi_bo"),
        # Message tự do (dấu cách, chữ hoa, có thể chép input người dùng) → chỉ log tên class.
        pytest.param("Bad Input: Chi phí email", "PlanBuildError", id="message_tu_do"),
    ],
)
async def test_builder_error_drop_is_logged_with_safe_detail(monkeypatch, caplog, message, detail):
    # Kiểm tra builder raise PlanBuildError cho ứng viên → log reason=build_error + detail an toàn, không pending_plan.
    real_build = ticket_adapters.build_query_plan

    def failing_build(analysis, **kwargs):
        if analysis.status == PlannerStatus.READY:
            raise PlanBuildError(message)
        return real_build(analysis, **kwargs)

    monkeypatch.setattr(ticket_adapters, "build_query_plan", failing_build)
    caplog.set_level(logging.INFO)
    record = await _proposal_service(PROPOSAL_ANALYSIS, MATCH_AD_SPEND).create(
        TicketCreate(question=PROPOSAL_QUESTION), MGR,
    )

    _assert_no_proposal(record)
    assert _dropped(caplog) == [f"planner_proposal_dropped reason=build_error detail={detail}"]
    assert "Bad Input" not in caplog.text


async def test_too_broad_candidate_drop_is_logged_with_status(caplog):
    # Kiểm tra ứng viên ra plan too_broad → log reason=build_too_broad (status của builder), không pending_plan.
    from src.agents.plan_builder import QueryValidator
    from src.services.ticket_service import LlmPlanner

    validator = Mock(spec=QueryValidator)
    validator.estimate_rows.return_value = 10**9
    planner = LlmPlanner(_scripted_llm(PROPOSAL_ANALYSIS, MATCH_AD_SPEND), validator=validator, max_rows_scanned=1)
    caplog.set_level(logging.INFO)
    record = await TicketService(InMemoryTicketRepository(), planner, now=_clock()).create(
        TicketCreate(question=PROPOSAL_QUESTION), MGR,
    )

    _assert_no_proposal(record)
    assert _dropped(caplog) == ["planner_proposal_dropped reason=build_too_broad"]


async def test_candidate_without_period_label_is_dropped(monkeypatch, caplog):
    # Kiểm tra plan ứng viên READY nhưng kỳ không có nhãn (_period_label → None) → không proposal, đúng 1 dòng dropped.
    monkeypatch.setattr(ticket_adapters, "_period_label", lambda *args: None)
    caplog.set_level(logging.INFO)
    record = await _proposal_service(PROPOSAL_ANALYSIS, MATCH_AD_SPEND).create(
        TicketCreate(question=PROPOSAL_QUESTION), MGR,
    )

    _assert_no_proposal(record)
    assert _dropped(caplog) == ["planner_proposal_dropped reason=period_label"]


def test_refusal_without_error_drops_proposal(caplog):
    # Kiểm tra _propose khi kết quả gốc không có error (không có chỗ gắn proposal) → trả nguyên refused, reason=no_refusal_error.
    from src.agents.planner import PlannerAnalysis, PlannerTicket, _channel_scope_candidate
    from src.services.ticket_service import LlmPlanner

    candidate = _channel_scope_candidate(
        PlannerAnalysis.model_validate_json(json.dumps(PROPOSAL_ANALYSIS)), PlannerTicket(question=PROPOSAL_QUESTION), None,
    )
    refused = PlanBuildResult(status=PlannerStatus.NEEDS_CLARIFICATION, plan=None, error=None, bindings={})
    caplog.set_level(logging.INFO)

    result = LlmPlanner()._propose(refused, candidate, 1, None)

    assert result is refused
    assert _dropped(caplog) == ["planner_proposal_dropped reason=no_refusal_error"]


async def test_verifier_rejection_drop_is_logged(caplog):
    # Kiểm tra verifier bác ứng viên → log reason=verifier (Planner), không pending_plan.
    unclear = {"verdict": "unclear", "metric": None, "quote": None}
    caplog.set_level(logging.INFO)
    record = await _proposal_service(PROPOSAL_ANALYSIS, unclear).create(TicketCreate(question=PROPOSAL_QUESTION), MGR)

    _assert_no_proposal(record)
    assert _dropped(caplog) == ["planner_proposal_dropped reason=verifier"]


async def test_last_turn_drop_is_logged_with_ticket_id(caplog):
    # Kiểm tra lượt làm rõ thứ 3 ra proposal → log reason=clarification_limit kèm id ticket, chỉ 1 lần, xóa pending.
    service = _service(needs_clarification(), needs_clarification(), needs_clarification(), proposing())
    ticket_id = (await service.create(TicketCreate(question="ROAS?"), MGR)).ticket.ticket_id
    caplog.set_level(logging.INFO)
    for i in range(3):
        record = await service.clarify(ticket_id, ClarificationAnswer(choice=f"Lựa chọn {i}"), MGR)

    assert (record.error.proposal, record.pending_plan, record.pending_bindings) == (None, None, {})
    assert _dropped(caplog) == [f"planner_proposal_dropped reason=clarification_limit id={ticket_id}"]


async def test_confirm_rejects_joined_question_over_limit():
    """Review PR #124 mục 1: câu gốc dài + dòng "Xác nhận: …" vượt 2000 ký tự → 422, ticket không đổi, không tính lượt.

    Trước khi sửa: confirm thành công, rồi Gate 1 revise ghép câu > 2000 → PlannerTicket ValidationError → 500.
    """
    service = _service(proposing())
    record = await service.create(TicketCreate(question="R" * 1990), MGR)
    before = (record.ticket, record.error, list(record.clarifications), record.pending_plan)

    with pytest.raises(InvalidTicketRequestError, match="quá dài"):
        await service.clarify(record.ticket.ticket_id, CONFIRM, MGR)

    record = service.get(record.ticket.ticket_id, MGR)
    assert (record.ticket, record.error, record.clarifications, record.pending_plan) == before


async def test_gate1_revise_refusal_never_carries_proposal():
    """Review PR #124 mục 5: revise ra needs_clarification kèm proposal (stub revise gọi plan) → 422 không mang proposal.

    Analyst không có nút [Đúng]; message về câu hỏi lại chung, plan đề xuất không được lưu vào pending.
    """
    service = _service(ready(), proposing())
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    with pytest.raises(PlanRevisionError) as refused:
        await service.decide_plan(ticket_id, REVISE, ANA, FakeConnector())

    assert refused.value.error.proposal is None
    assert refused.value.error.message == "Cần làm rõ yêu cầu phân tích."
    record = service.get(ticket_id, ANA)
    assert (record.ticket.status, record.plan.revision) == ("awaiting_plan_approval", 1)
    assert (record.pending_plan, record.pending_bindings) == (None, {})


async def test_chat_more_after_proposal_drops_pending_when_still_vague():
    """Kiểm tra "Chat thêm" sau proposal mà Planner vẫn hỏi lại (không đề xuất) → pending bị xóa, [Đúng] sau đó → 409."""
    service = _service(proposing(), needs_clarification())
    ticket_id = (await service.create(TicketCreate(question="ROAS?"), MGR)).ticket.ticket_id

    record = await service.clarify(ticket_id, ClarificationAnswer(choice="Ý tôi là kênh khác"), MGR)

    assert record.error.proposal is None
    assert (record.pending_plan, record.pending_bindings) == (None, {})
    with pytest.raises(TicketConflictError, match="Không có đề xuất"):
        await service.clarify(ticket_id, CONFIRM, MGR)


async def test_confirmed_ticket_view_hides_pending_and_shows_confirm_line():
    """Kiểm tra sau [Đúng]: Manager thấy dòng "Xác nhận: …" trong clarifications, không thấy plan / pending."""
    service = _service(proposing())
    ticket_id = (await service.create(TicketCreate(question="ROAS?"), MGR)).ticket.ticket_id

    view = service.view(await service.clarify(ticket_id, CONFIRM, MGR), MGR)

    assert view.ticket.status == "awaiting_plan_approval"
    assert view.clarifications == ["Xác nhận: Ý bạn là: ROAS đối soát tháng 10/2026?"]
    assert view.plan is None and "pending" not in view.model_dump_json()


# ----- #120: 2 lượt /clarification đồng thời trên ticket có proposal (khóa theo ticket_id) -----

STILL_VAGUE = {
    "status": "needs_clarification", "intent": None, "domains": [], "metrics": [], "filters": None,
    "suggestions": ["Cho biết kênh cần lấy."],
}
CHAT_MORE = ClarificationAnswer(choice="Tính cả email nữa")


def _llm_steps(*steps):
    """Build a fake LLM answering each call with the next step: a JSON dict, or an exception to raise.

    Args:
        *steps: Classifier / verifier payloads in call order; an ``Exception`` instance makes that
            call fail like a provider error. A call past the last step raises ``StopIteration``.

    Returns:
        A runnable usable as ``LlmPlanner(llm=...)``.
    """
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    queue = iter(steps)

    def answer(_):
        step = next(queue)
        if isinstance(step, Exception):
            raise step
        return AIMessage(content=json.dumps(step))

    return RunnableLambda(answer)


async def _proposal_ticket(*later_steps):
    """Create a ticket that carries a proposal, with a counting store and extra LLM steps for later turns.

    Returns:
        ``(service, record)``: record in needs_clarification with ``error.proposal`` and ``pending_plan``.
    """
    from src.services.ticket_service import LlmPlanner

    planner = LlmPlanner(_llm_steps(PROPOSAL_ANALYSIS, MATCH_AD_SPEND, *later_steps))
    service = TicketService(CountingRepository(), planner, now=_clock())
    record = await service.create(TicketCreate(question=PROPOSAL_QUESTION), MGR)
    assert record.error.proposal is not None and record.pending_plan is not None
    return service, record


async def test_double_confirm_uses_pending_plan_once(caplog):
    # Kiểm tra 2 lần bấm [Đúng] cùng lúc: đúng 1 lần sang Gate 1 với pending_plan, lần kia 409, chỉ 1 dòng "Xác nhận".
    service, record = await _proposal_ticket()  # không còn bước LLM nào: gọi LLM thêm là StopIteration
    ticket_id, pending_plan, pending_bindings = record.ticket.ticket_id, record.pending_plan, record.pending_bindings
    interpretation = record.error.proposal.interpretation
    saves = service.store.saves
    caplog.set_level(logging.INFO, logger="ai20k.tickets")

    outcomes = await asyncio.gather(
        service.clarify(ticket_id, CONFIRM, MGR),
        service.clarify(ticket_id, CONFIRM, MGR),
        return_exceptions=True,
    )

    conflicts = [o for o in outcomes if isinstance(o, TicketConflictError)]
    assert len(conflicts) == 1 and "awaiting_plan_approval" in conflicts[0].message
    final = service.get(ticket_id, MGR)
    assert final.ticket.status == "awaiting_plan_approval"
    assert (final.plan, final.bindings, final.error) == (pending_plan, pending_bindings, None)
    assert (final.pending_plan, final.pending_bindings) == (None, {})
    assert final.clarifications == [f"Xác nhận: {interpretation}"]
    assert service.store.saves - saves == 1
    assert caplog.text.count("ticket_proposal_confirmed") == 1


async def test_chat_more_then_confirm_waits_for_lock_and_finds_no_proposal():
    # Kiểm tra "Chat thêm" (await Planner trong lock) chạy trước [Đúng]: [Đúng] chờ khóa, thấy proposal đã bị bỏ → 409.
    service, record = await _proposal_ticket(STILL_VAGUE)
    ticket_id = record.ticket.ticket_id

    chat, confirm = await asyncio.gather(
        service.clarify(ticket_id, CHAT_MORE, MGR),
        service.clarify(ticket_id, CONFIRM, MGR),
        return_exceptions=True,
    )

    assert isinstance(confirm, TicketConflictError) and confirm.message == "Không có đề xuất để xác nhận"
    assert chat.ticket.status == "needs_clarification" and chat.error.proposal is None
    final = service.get(ticket_id, MGR)
    assert (final.plan, final.pending_plan, final.pending_bindings) == (None, None, {})
    assert final.clarifications == [CHAT_MORE.choice]  # [Đúng] không ghi thêm dòng nào


async def test_confirm_then_chat_more_skips_planner():
    # Kiểm tra [Đúng] chạy trước "Chat thêm": ticket đã sang Gate 1 → "Chat thêm" 409, không gọi Planner / LLM.
    service, record = await _proposal_ticket()  # gọi LLM thêm là StopIteration → test vỡ
    ticket_id, pending_plan = record.ticket.ticket_id, record.pending_plan

    confirm, chat = await asyncio.gather(
        service.clarify(ticket_id, CONFIRM, MGR),
        service.clarify(ticket_id, CHAT_MORE, MGR),
        return_exceptions=True,
    )

    assert confirm.ticket.status == "awaiting_plan_approval" and confirm.plan == pending_plan
    assert isinstance(chat, TicketConflictError) and "awaiting_plan_approval" in chat.message
    assert len(service.get(ticket_id, MGR).clarifications) == 1


async def test_planner_error_in_chat_more_keeps_proposal_confirmable():
    # Kiểm tra lỗi giữa luồng: "Chat thêm" gặp LLM lỗi (PlannerError) → ticket không đổi, [Đúng] chờ sau vẫn dùng được pending.
    from src.agents.planner import PlannerError

    service, record = await _proposal_ticket(RuntimeError("provider down"))
    ticket_id, pending_plan = record.ticket.ticket_id, record.pending_plan
    interpretation = record.error.proposal.interpretation  # record bị mutate sau confirm → lấy trước
    saves = service.store.saves

    chat, confirm = await asyncio.gather(
        service.clarify(ticket_id, CHAT_MORE, MGR),
        service.clarify(ticket_id, CONFIRM, MGR),
        return_exceptions=True,
    )

    assert isinstance(chat, PlannerError) and str(chat) == "provider_request_failed"
    assert confirm.ticket.status == "awaiting_plan_approval" and confirm.plan == pending_plan
    final = service.get(ticket_id, MGR)
    assert final.clarifications == [f"Xác nhận: {interpretation}"]  # lượt lỗi không ghi gì
    assert service.store.saves - saves == 1
