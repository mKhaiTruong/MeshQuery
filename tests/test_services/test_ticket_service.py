"""Test TicketService: chuyển trạng thái ticket qua 2 cổng duyệt (contract mục 2–5).

Planner + connector là bản giả (không LLM, không DB); ReportBuilder dùng RawReportBuilder thật.
"""

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

import pytest

from src.agents.plan_builder import PlanBuildError, PlanBuildResult
from src.models.schemas import (
    ClarificationAnswer,
    DomainResult,
    DraftReport,
    Error,
    EvidenceBundle,
    EvidenceRow,
    OperationType,
    PlanDecision,
    PlannerStatus,
    QueryPlan,
    QueryPlanStatus,
    ReportDecision,
    TicketCreate,
)
from src.services import ticket_adapters, ticket_service
from src.services.db_connectors import ConnectorError, QueryResult
from src.services.executor import ForbiddenDomainsError
from src.services.report_builder import RawReportBuilder
from src.services.report_builder_adapter import ReportBuilderAdapter
from src.services.report_generator import InvalidEvidenceError, build_draft
from src.services.report_regeneration import ReportRegenerationError, ReportRegenerationResult
from src.services.ticket_service import (
    PLAN_REVISE_EXAMPLES,
    REPORT_REVISE_SUGGESTIONS,
    UC03_REVISE_EXAMPLES,
    InMemoryTicketRepository,
    InvalidTicketRequestError,
    PlanRevisionError,
    ReportRevisionError,
    TicketConflictError,
    TicketNotFoundError,
    TicketService,
)

QUESTION = "Tháng 10, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"
SUGGESTIONS = ["Tháng 10/2026", "Tháng 9/2026"]
BINDINGS = {
    "q_mkt_1": {"period_start": "2026-10-01", "period_end": "2026-11-01"},
    "q_sales_1": {"period_start": "2026-10-01", "period_end": "2026-11-01", "as_of_date": "2026-12-05"},
}


@dataclass(frozen=True)
class User:
    user_id: str
    role: str
    domains: frozenset[str] = frozenset()


MGR = User("mgr_01", "manager")
MGR_2 = User("mgr_02", "manager")
ANA = User("ana_all", "analyst", frozenset({"marketing", "sales"}))
ANA_MKT = User("ana_mkt", "analyst", frozenset({"marketing"}))


# ----- dữ liệu giả -----


def _query(domain, query_id, variant=False):
    query = {
        "query_id": query_id, "domain": domain, "period": "2026-10", "source": "postgres",
        "template_id": f"tpl_{domain}", "template_version": 1, "kind": "template", "sql": "SELECT 1",
        "est_cost": {"rows_scanned": 0},
    }
    if variant:
        query |= {"kind": "variant", "diff_from_template": "+ AND x >= 500000", "variant_reason": "Ngưỡng 500k"}
    return query


def _plan(status="awaiting_approval", variant=False, revision=1):
    return QueryPlan.model_validate({
        "status": status, "revision": revision, "domains": ["marketing", "sales"], "metrics": ["reconciled_roas"],
        "operations": [{"op": "ratio", "args": {"name": "reconciled_roas", "num": "reconciled_revenue", "den": "ad_spend"}}],
        "params": {"period_start": "2026-10-01", "period_end": "2026-11-01", "attribution": "linear", "currency": "VND"},
        "summary": "Reconciled ROAS theo campaign",
        "queries": [_query("marketing", "q_mkt_1"), _query("sales", "q_sales_1", variant=variant)],
    })


def ready(**kwargs):
    return PlanBuildResult(status=PlannerStatus.READY, plan=_plan(**kwargs), bindings=BINDINGS)


def needs_clarification():
    error = Error(code="needs_clarification", message="Bạn muốn xem kỳ nào?", suggestions=SUGGESTIONS)
    return PlanBuildResult(status=PlannerStatus.NEEDS_CLARIFICATION, error=error)


def too_broad(revision=1):
    error = Error(code="too_broad", message="Quét quá nhiều", suggestions=["Thu hẹp kênh"])
    plan = _plan("too_broad", revision=revision)
    return PlanBuildResult(status=QueryPlanStatus.TOO_BROAD, plan=plan, error=error, bindings=BINDINGS)


def unsupported():
    error = Error(code="unsupported", message="Yêu cầu nằm ngoài phạm vi phân tích hiện tại.")
    return PlanBuildResult(status=PlannerStatus.UNSUPPORTED, error=error)


def mkt_result(period="2026-10"):
    rows = [{"period": period, "campaign_id": "tt_3007", "ad_spend": 100, "attributed_revenue": 650}]
    return QueryResult("marketing", ["period", "campaign_id", "ad_spend", "attributed_revenue"], rows, 1, 4.2)


def sales_result():
    rows = [{"period": "2026-10", "campaign_id": "tt_3007", "reconciled_revenue": 260}]
    return QueryResult("sales", ["period", "campaign_id", "reconciled_revenue"], rows, 1, 6.8)


class FakePlanner:
    """Planner giả: trả lần lượt các `PlanBuildResult` (hoặc raise Exception) cho sẵn, ghi lại input nhận được."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.tickets = []
        self.revisions = []  # (feedback, revision plan cũ, revision yêu cầu)

    async def plan(self, ticket, *, revision=1, knowledge_scope=None):
        self.tickets.append(ticket)
        return self._next()

    async def revise(self, ticket, current_plan, feedback, *, revision):
        self.tickets.append(ticket)
        self.revisions.append((feedback, current_plan.revision, revision))
        return self._next()

    def _next(self):
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class FakeConnector:
    """Connector giả: trả QueryResult theo domain (Exception thì raise), ghi lại mọi lần gọi."""

    def __init__(self, results=None):
        self.results = results or {"marketing": mkt_result(), "sales": sales_result()}
        self.calls = []

    def run_query(self, domain, sql, params=None, max_rows=None):
        self.calls.append((domain, dict(params or {})))
        outcome = self.results[domain]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _clock():
    ticks = iter(datetime(2026, 11, 21, 8, 0, tzinfo=UTC) + timedelta(seconds=i) for i in range(100))
    return lambda: next(ticks)


class FakeReviser:
    """ReportReviser giả: trả lần lượt kết quả cho sẵn (callable thì gọi với draft hiện tại), ghi lại input."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []  # (report_id, feedback, revision, current_revision)

    async def regenerate(self, draft, feedback, *, revision, current_revision):
        self.calls.append((draft.report_id, feedback, revision, current_revision))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome(draft, revision) if callable(outcome) else outcome


def regenerated(summary="Lời trình bày lại"):
    """Kết quả ready giả: draft mới cùng evidence, draft của B luôn mang revision mặc định 1."""

    def build(draft, revision):
        new = draft.model_copy(update={"report_id": f"rp_r{revision}", "summary_text": summary})
        return ReportRegenerationResult(status="ready", draft=new, revision=revision)

    return build


def _service(*outcomes, report_builder=None, reviser=None):
    return TicketService(
        InMemoryTicketRepository(), FakePlanner(*outcomes), report_builder=report_builder or RawReportBuilder(lambda: "rp_1"),
        report_reviser=reviser or FakeReviser(), now=_clock(),
    )


APPROVE = PlanDecision(action="approve", revision=1)
PUBLISH = ReportDecision(action="approve", revision=1)


async def _at_gate2(service):
    record = await service.create(TicketCreate(question=QUESTION), MGR)
    await service.decide_plan(record.ticket.ticket_id, APPROVE, ANA, FakeConnector())
    return record.ticket.ticket_id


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
    assert not any(secret_feedback in m or QUESTION in m or "999" in m for m in messages)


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


# ----- Gate 2 -----


async def test_gate2_reject_stores_feedback():
    """Kiểm tra Gate 2 reject lưu feedback cho Manager xem."""
    service = _service(ready())
    rejected = await _at_gate2(service)

    record = await service.decide_report(rejected, ReportDecision(action="reject", revision=1, feedback="Thiếu kênh"), ANA)
    assert (record.ticket.status, record.ticket.feedback) == ("rejected", "Thiếu kênh")


def uc03_ready():
    """Plan UC03 (có `flag_roas_gap`) để grounding policy kiểm được lời tóm tắt."""
    data = _plan().model_dump() | {
        "metrics": ["reported_roas", "reconciled_roas"],
        "operations": [{"op": "flag_roas_gap", "args": {}}],
    }
    return PlanBuildResult(status=PlannerStatus.READY, plan=QueryPlan.model_validate(data), bindings=BINDINGS)


class Uc03ReportBuilder(RawReportBuilder):
    """ReportBuilder giả dựng draft UC03 thật qua `build_draft`: tt_awareness Reported 6.5, Reconciled 2.6."""

    def build(self, plan, domain_results):
        row = EvidenceRow(
            period="2026-10", campaign_id="tt_awareness", campaign_name="Tt Awareness", channel="tiktok",
            ad_spend=100, attributed_revenue=650, reconciled_revenue=260, reported_roas=6.5, reconciled_roas=2.6,
            reported_high=True, reconciled_low=True, flagged=True, currency="VND",
        )
        marketing = DomainResult(
            query_id="q_mkt_1", domain="marketing", status="ok", elapsed_ms=5,
            columns=["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"],
            rows=[["2026-10", "tt_awareness", "Tt Awareness", "tiktok", 100, 650]],
        )
        sales = DomainResult(
            query_id="q_sales_1", domain="sales", status="ok", elapsed_ms=7,
            columns=["period", "campaign_id", "reconciled_revenue"], rows=[["2026-10", "tt_awareness", 260]],
        )
        evidence = EvidenceBundle.model_validate({
            "plan_revision": plan.revision, "domain_results": [marketing, sales], "rows": [row],
            "thresholds": {"2026-10": {"reported_roas_median": 6.5, "low_ratio": 0.7, "campaigns_with_spend": 1}},
            "checks": {"grain": "pass", "number": "skipped"},
        })
        return build_draft(plan, evidence).model_copy(update={"report_id": self._new_report_id()})


# Analyst sửa lời (bullet `*`, đảo thứ tự metric) nhưng giữ nguyên số evidence.
UC03_EDITED = "Kỳ 2026-10:\n* Tt Awareness (tt_awareness): Reconciled ROAS 2.6; Reported ROAS 6.5."


async def test_gate2_edited_summary_with_grounded_numbers_publishes():
    """Kiểm tra Analyst sửa lời nhưng giữ đúng số evidence → publish đúng lời đã sửa."""
    service = _service(uc03_ready(), report_builder=Uc03ReportBuilder(lambda: "rp_1"))
    ticket_id = await _at_gate2(service)

    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=UC03_EDITED), ANA)
    assert record.ticket.status == "published"
    assert record.published_report.summary_text == UC03_EDITED


async def test_gate2_edited_summary_with_wrong_number_is_422_and_ticket_unchanged():
    """Kiểm tra sửa Reconciled ROAS tt_awareness 2.6 → 5.0 bị chặn (422), ticket/draft/revision giữ nguyên."""
    service = _service(uc03_ready(), report_builder=Uc03ReportBuilder(lambda: "rp_1"))
    ticket_id = await _at_gate2(service)
    before = service.get(ticket_id, ANA)
    draft_before = before.draft_report.model_copy(deep=True)

    wrong = UC03_EDITED.replace("Reconciled ROAS 2.6", "Reconciled ROAS 5.0")
    with pytest.raises(InvalidTicketRequestError) as exc:
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=wrong), ANA)

    assert str(exc.value)  # mang grounding.detail cho UI
    after = service.get(ticket_id, ANA)
    assert after.ticket.status == "awaiting_report_review"
    assert after.published_report is None
    assert after.draft_report == draft_before
    assert after.draft_report.revision == draft_before.revision
    # vẫn approve lại được bằng lời đúng số
    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=UC03_EDITED), ANA)
    assert record.ticket.status == "published"


class NoSummaryBuilder(Uc03ReportBuilder):
    """ReportBuilder cắm thay (như aggregator của B) trả draft không có lời: Number check fail."""

    def build(self, plan, domain_results):
        draft = super().build(plan, domain_results)
        evidence = {**draft.evidence.model_dump(), "checks": {"grain": "pass", "number": "fail"}}
        return DraftReport.model_validate({"report_id": draft.report_id, "summary_text": None, "evidence": evidence})


async def test_gate2_requires_edited_summary_when_draft_has_none():
    """Kiểm tra ReportBuilder khác cắm qua Protocol; draft summary null → approve thiếu edited_summary → 422."""
    service = _service(uc03_ready(), report_builder=NoSummaryBuilder(lambda: "rp_b"))
    ticket_id = await _at_gate2(service)

    with pytest.raises(InvalidTicketRequestError):
        await service.decide_report(ticket_id, PUBLISH, ANA)
    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=UC03_EDITED), ANA)
    assert (record.published_report.report_id, record.published_report.summary_text) == ("rp_b", UC03_EDITED)


def metric_ready():
    """Plan query_metric ad_spend/total chỉ Marketing; draft render tất định từ evidence."""
    data = _plan().model_dump() | {
        "domains": ["marketing"],
        "metrics": ["ad_spend"],
        "operations": [
            {"op": "aggregate", "args": {"by": ["period", "campaign_id"]}},
            {"op": "query_metric", "args": {"metric": "ad_spend", "scope": "total"}},
        ],
        "queries": [_query("marketing", "q_mkt_1")],
    }
    plan = QueryPlan.model_validate(data)
    return PlanBuildResult(status=PlannerStatus.READY, plan=plan, bindings={"q_mkt_1": BINDINGS["q_mkt_1"]})


METRIC_SUMMARY = "Chi phí quảng cáo kỳ 2026-10 trên tập chiến dịch Marketing theo kế hoạch. Giá trị tổng hợp là 100 VND."


def _metric_service():
    return _service(metric_ready(), report_builder=ReportBuilderAdapter(Mock()))


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        (
            [{"period": "2026-10", "campaign_id": "tt_3007", "ad_spend": 100, "attributed_revenue": 650}] * 2,
            "campaign bị lặp trong cùng kỳ",
        ),
        (
            [{"period": "2026-09", "campaign_id": "tt_3007", "ad_spend": 100, "attributed_revenue": 650}],
            "không thuộc kỳ của kế hoạch",
        ),
        (
            [{"period": "2026-10", "campaign_id": "tt_3007", "ad_spend": -5, "attributed_revenue": 650}],
            "chi phí quảng cáo âm",
        ),
    ],
    ids=["duplicate_row", "period_mismatch", "negative_spend"],
)
async def test_query_metric_data_error_names_the_real_cause(rows, expected):
    """Kiểm tra lỗi dữ liệu INT-02 (1 domain): vẫn failed + grain_error, nhưng lời nhắn nêu đúng lý do."""
    service = _metric_service()
    columns = ["period", "campaign_id", "ad_spend", "attributed_revenue"]
    connector = FakeConnector({"marketing": QueryResult("marketing", columns, rows, len(rows), 4.2)})
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    record = await service.decide_plan(ticket_id, APPROVE, ANA, connector)

    assert (record.ticket.status, record.error.code, record.draft_report) == ("failed", "grain_error", None)
    assert expected in record.error.message
    assert "2 domain" not in record.error.message


async def test_gate2_query_metric_large_vnd_total_uses_grouped_format():
    """Kiểm tra tổng 400 triệu: draft ghi "400.000.000 VND", Number check pass; Gate 2 nhận đúng bản đó, chặn format cũ."""
    service = _metric_service()
    rows = [{"period": "2026-10", "campaign_id": "tt_3007", "ad_spend": "400000000.00", "attributed_revenue": 650}]
    columns = ["period", "campaign_id", "ad_spend", "attributed_revenue"]
    connector = FakeConnector({"marketing": QueryResult("marketing", columns, rows, 1, 4.2)})
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id
    await service.decide_plan(ticket_id, APPROVE, ANA, connector)

    draft = service.get(ticket_id, ANA).draft_report
    assert draft.summary_text.endswith("Giá trị tổng hợp là 400.000.000 VND.")
    assert draft.evidence.checks.number == "pass"

    old_format = draft.summary_text.replace("400.000.000", "400000000.00")
    with pytest.raises(InvalidTicketRequestError, match="does not match"):
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=old_format), ANA)
    record = await service.decide_report(
        ticket_id, ReportDecision(action="approve", revision=1, edited_summary=draft.summary_text), ANA
    )
    assert record.ticket.status == "published"


async def test_gate2_query_metric_edited_summary_matching_render_publishes():
    """Kiểm tra query_metric: edited_summary đúng lời render (kể cả thừa khoảng trắng) → publish."""
    service = _metric_service()
    ticket_id = await _at_gate2(service)
    assert service.get(ticket_id, ANA).draft_report.summary_text == METRIC_SUMMARY

    edited = f"  {METRIC_SUMMARY}\n"
    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=edited), ANA)
    assert record.ticket.status == "published"
    assert record.published_report.summary_text == edited
    # Bảng copy nguyên từ evidence của draft sang report đã publish.
    table = record.published_report.metric_table
    assert table is not None and table == record.draft_report.evidence.metric_table
    assert [(row.campaign_id, row.value) for row in table.rows] == [("tt_3007", 100)]


async def test_gate2_query_metric_edited_summary_wrong_number_is_422_and_ticket_unchanged():
    """Kiểm tra query_metric: sửa tổng 100 → 150 VND bị chặn (422), ticket/draft giữ nguyên."""
    service = _metric_service()
    ticket_id = await _at_gate2(service)
    draft_before = service.get(ticket_id, ANA).draft_report.model_copy(deep=True)

    wrong = METRIC_SUMMARY.replace("100 VND", "150 VND")
    with pytest.raises(InvalidTicketRequestError, match="does not match"):
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=wrong), ANA)

    after = service.get(ticket_id, ANA)
    assert after.ticket.status == "awaiting_report_review"
    assert after.published_report is None
    assert after.draft_report == draft_before


async def test_gate2_uc03_edited_summary_keeps_final_grounding(monkeypatch):
    """Kiểm tra plan UC03 vẫn đi validate_final_report_grounding, không chạm nhánh metric."""
    metric_check = Mock(side_effect=AssertionError("metric grounding"))
    monkeypatch.setattr(ticket_adapters, "validate_metric_summary", metric_check)
    service = _service(uc03_ready(), report_builder=Uc03ReportBuilder(lambda: "rp_1"))
    ticket_id = await _at_gate2(service)

    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=UC03_EDITED), ANA)
    assert record.ticket.status == "published"
    metric_check.assert_not_called()


def _classifier_llm(analysis: dict, *, metric_quote: str | None = None):
    """Trả fixture classifier và, khi có, fixture xác minh metric."""
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    if metric_quote is None:
        return RunnableLambda(lambda _: AIMessage(content=json.dumps(analysis)))
    mock_responses = iter([analysis, {"verdict": "match", "metric": analysis["metrics"][0], "quote": metric_quote}])
    return RunnableLambda(lambda _: AIMessage(content=json.dumps(next(mock_responses))))


@pytest.mark.parametrize(
    ("question", "analysis", "summary"),
    [
        (
            "Chi phí quảng cáo tháng 10/2026",
            {"status": "ready", "intent": "query_metric", "metrics": ["ad_spend"], "domains": ["marketing"]},
            "Chi phí quảng cáo kỳ 2026-10 trên tập chiến dịch Marketing theo kế hoạch. Giá trị tổng hợp là 100 VND.",
        ),
        (
            "Reconciled ROAS tháng 10/2026",
            {"status": "ready", "intent": "query_metric", "metrics": ["reconciled_roas"], "domains": ["marketing", "sales"]},
            # 260 / 100 = 2.60 (tt_3007 có ở cả Marketing và Sales).
            "Reconciled ROAS kỳ 2026-10 trên tập chiến dịch Marketing đối soát với Sales. Giá trị tổng hợp là 2.60 lần.",
        ),
    ],
    ids=["ad_spend_marketing", "reconciled_roas_two_domains"],
)
async def test_query_metric_runtime_end_to_end_with_real_registry(question, analysis, summary):
    """Kiểm tra query_metric bật runtime: Planner + registry thật → Gate 1 → draft render tất định → Gate 2 → published."""
    from src.services.metric_evidence import build_metric_evidence
    from src.services.metric_report import render_metric_summary
    from src.services.ticket_service import LlmPlanner

    service = TicketService(
        InMemoryTicketRepository(), LlmPlanner(_classifier_llm(analysis, metric_quote=question)),
        report_reviser=FakeReviser(), now=_clock(),
    )
    record = await service.create(TicketCreate(question=question), MGR)
    ticket_id = record.ticket.ticket_id
    assert record.ticket.status == "awaiting_plan_approval"
    plan = service.get_plan(ticket_id, ANA)
    assert plan.operations[-1].op == "query_metric"
    assert plan.operations[-1].args == {"metric": analysis["metrics"][0], "scope": "total"}
    assert {query.domain for query in plan.queries} == set(analysis["domains"])
    assert {query.period for query in plan.queries} == {"2026-10"}

    record = await service.decide_plan(ticket_id, APPROVE, ANA, FakeConnector())
    assert record.ticket.status == "awaiting_report_review"
    draft = record.draft_report
    assert draft.summary_text == render_metric_summary(build_metric_evidence(plan, draft.evidence.domain_results))
    assert draft.summary_text == summary
    assert draft.evidence.checks.number == "pass"

    record = await service.decide_report(ticket_id, PUBLISH, ANA)
    assert record.ticket.status == "published"
    assert record.published_report.summary_text == summary
    assert record.published_report.report_id == draft.report_id
    assert [source.domain for source in record.published_report.sources] == analysis["domains"]


def _rank_connector():
    """3 campaign Marketing + Sales cho xếp hạng: spend 300 / 100 / 200, Sales thiếu gg_1 (left join → 0)."""
    mkt_columns = ["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"]
    mkt = [
        {"period": "2026-10", "campaign_id": "fb_1", "campaign_name": "FB A", "channel": "facebook",
         "ad_spend": 300, "attributed_revenue": 900},
        {"period": "2026-10", "campaign_id": "gg_1", "campaign_name": "GG B", "channel": "google",
         "ad_spend": 100, "attributed_revenue": 300},
        {"period": "2026-10", "campaign_id": "tt_1", "campaign_name": "TT C", "channel": "tiktok",
         "ad_spend": 200, "attributed_revenue": 100},
    ]
    sales = [
        {"period": "2026-10", "campaign_id": "fb_1", "reconciled_revenue": 600},
        {"period": "2026-10", "campaign_id": "tt_1", "reconciled_revenue": 50},
    ]
    return FakeConnector({
        "marketing": QueryResult("marketing", mkt_columns, mkt, 3, 1.0),
        "sales": QueryResult("sales", ["period", "campaign_id", "reconciled_revenue"], sales, 2, 1.0),
    })


@pytest.mark.parametrize(
    ("question", "analysis", "args", "summary"),
    [
        (
            "Top 2 chiến dịch theo chi phí quảng cáo tháng 10/2026",
            {"status": "ready", "intent": "rank_metric", "metrics": ["ad_spend"], "domains": ["marketing"]},
            {"metric": "ad_spend", "limit": 2, "direction": "desc"},
            "Chi phí quảng cáo kỳ 2026-10, 2 chiến dịch cao nhất:\n1. FB A (fb_1): 300 VND\n2. TT C (tt_1): 200 VND",
        ),
        (
            "Bottom 2 chiến dịch theo Reconciled ROAS tháng 10/2026",
            {"status": "ready", "intent": "rank_metric", "metrics": ["reconciled_roas"], "domains": ["marketing", "sales"]},
            {"metric": "reconciled_roas", "limit": 2, "direction": "asc"},
            # gg_1 không có Sales → 0 / 100 = 0.00; tt_1 = 50 / 200 = 0.25; fb_1 = 600 / 300 = 2.00 bị cắt.
            "Reconciled ROAS kỳ 2026-10, 2 chiến dịch thấp nhất:\n1. GG B (gg_1): 0.00 lần\n2. TT C (tt_1): 0.25 lần",
        ),
    ],
    ids=["ad_spend_top2", "reconciled_roas_bottom2"],
)
async def test_rank_metric_runtime_end_to_end_with_real_registry(question, analysis, args, summary):
    """Kiểm tra rank_metric bật runtime: Planner + registry thật → Gate 1 → draft render tất định
    → Gate 2 chặn lời sửa lệch số (422) → approve lời đúng → published kèm bảng đã xếp hạng."""
    from src.services.metric_evidence import build_rank_table
    from src.services.rank_report import render_rank_summary
    from src.services.ticket_service import LlmPlanner

    service = TicketService(
        InMemoryTicketRepository(), LlmPlanner(_classifier_llm(analysis)), report_reviser=FakeReviser(), now=_clock(),
    )
    record = await service.create(TicketCreate(question=question), MGR)
    ticket_id = record.ticket.ticket_id
    assert record.ticket.status == "awaiting_plan_approval"
    plan = service.get_plan(ticket_id, ANA)
    assert plan.operations[-1].op == "rank_metric"
    assert plan.operations[-1].args == args
    assert {query.domain for query in plan.queries} == set(analysis["domains"])

    # Gate 1
    record = await service.decide_plan(ticket_id, APPROVE, ANA, _rank_connector())
    assert record.ticket.status == "awaiting_report_review"
    draft = record.draft_report
    table = build_rank_table(plan, draft.evidence.domain_results)
    assert draft.summary_text == render_rank_summary(table, limit=args["limit"], direction=args["direction"])
    assert draft.summary_text == summary
    assert draft.evidence.metric_table == table
    assert draft.evidence.checks.number == "pass"

    # Gate 2: sửa số → 422, ticket giữ nguyên
    wrong = summary.replace("200 VND", "250 VND").replace("0.25 lần", "0.30 lần")
    with pytest.raises(InvalidTicketRequestError, match="does not match"):
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=wrong), ANA)
    assert service.get(ticket_id, ANA).ticket.status == "awaiting_report_review"

    # Gate 2: đúng lời render (thừa khoảng trắng) → publish, bảng copy sang report
    edited = f"{summary}\n"
    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=edited), ANA)
    assert record.ticket.status == "published"
    assert record.published_report.summary_text == edited
    assert record.published_report.metric_table == table
    assert [row.campaign_id for row in record.published_report.metric_table.rows] == [
        line.split("(")[1].split(")")[0] for line in summary.split("\n")[1:]
    ]


@pytest.mark.parametrize(
    ("question", "analysis", "args", "summary"),
    [
        (
            "Chiến dịch nào có chi phí quảng cáo từ 150 VND trong tháng 10/2026?",
            {"status": "ready", "intent": "filter_metric", "metrics": ["ad_spend"], "domains": ["marketing"]},
            {"metric": "ad_spend", "operator": "gte", "value": "150", "unit": "VND"},
            "Chi phí quảng cáo kỳ 2026-10, 2 chiến dịch có giá trị từ 150 VND trở lên:\n"
            "- FB A (fb_1): 300 VND\n- TT C (tt_1): 200 VND",
        ),
        (
            "Chiến dịch nào có Reconciled ROAS < 2,5 lần tháng 10/2026?",
            {"status": "ready", "intent": "filter_metric", "metrics": ["reconciled_roas"], "domains": ["marketing", "sales"]},
            {"metric": "reconciled_roas", "operator": "lt", "value": "2.5", "unit": "ratio"},
            # fb_1 = 600 / 300 = 2.00; tt_1 = 50 / 200 = 0.25; gg_1 không có Sales → 0.00. Sắp giảm dần.
            "Reconciled ROAS kỳ 2026-10, 3 chiến dịch có giá trị nhỏ hơn 2.5 lần:\n"
            "- FB A (fb_1): 2.00 lần\n- TT C (tt_1): 0.25 lần\n- GG B (gg_1): 0.00 lần",
        ),
    ],
    ids=["ad_spend_gte_150", "reconciled_roas_lt_2_5"],
)
async def test_filter_metric_runtime_end_to_end_with_real_registry(question, analysis, args, summary):
    """Kiểm tra filter_metric bật runtime: Planner + registry thật → Gate 1 → draft render tất định
    → Gate 2 chặn lời sửa lệch số (422) → approve lời đúng → published kèm bảng đã lọc."""
    from src.services.filter_report import render_filter_summary
    from src.services.metric_evidence import build_filter_table, filter_threshold
    from src.services.ticket_service import LlmPlanner

    service = TicketService(
        InMemoryTicketRepository(), LlmPlanner(_classifier_llm(analysis)), report_reviser=FakeReviser(), now=_clock(),
    )
    record = await service.create(TicketCreate(question=question), MGR)
    ticket_id = record.ticket.ticket_id
    assert record.ticket.status == "awaiting_plan_approval"
    plan = service.get_plan(ticket_id, ANA)
    assert plan.operations[-1].op == "filter_metric"
    assert plan.operations[-1].args == args

    # Gate 1
    record = await service.decide_plan(ticket_id, APPROVE, ANA, _rank_connector())
    assert record.ticket.status == "awaiting_report_review"
    draft = record.draft_report
    operator, threshold = filter_threshold(plan)
    table = build_filter_table(plan, draft.evidence.domain_results)
    assert draft.summary_text == render_filter_summary(table, operator=operator, threshold=threshold)
    assert draft.summary_text == summary
    assert draft.evidence.metric_table == table
    assert draft.evidence.checks.number == "pass"

    # Gate 2: sửa số → 422, ticket giữ nguyên
    wrong = summary.replace("200 VND", "250 VND").replace("0.25 lần", "0.30 lần")
    with pytest.raises(InvalidTicketRequestError, match="does not match"):
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=wrong), ANA)
    assert service.get(ticket_id, ANA).ticket.status == "awaiting_report_review"

    # Gate 2: đúng lời render (thừa khoảng trắng) → publish, bảng copy sang report
    edited = f"  {summary}"
    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=edited), ANA)
    assert record.ticket.status == "published"
    assert record.published_report.summary_text == edited
    assert record.published_report.metric_table == table


class PeriodConnector:
    """Connector giả trả dữ liệu theo (domain, tháng của period_start): mỗi kỳ trend 1 kết quả riêng."""

    MKT_COLUMNS = ["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"]
    SALES_COLUMNS = ["period", "campaign_id", "reconciled_revenue"]

    def __init__(self, marketing, sales):
        # marketing: {period: [(campaign_id, name, spend)]}; sales: {period: [(campaign_id, revenue)]}
        self.marketing, self.sales = marketing, sales
        self.calls = []

    def run_query(self, domain, sql, params=None, max_rows=None):
        period = str((params or {})["period_start"])[:7]
        self.calls.append((domain, period))
        if domain == "marketing":
            rows = [
                {"period": period, "campaign_id": campaign_id, "campaign_name": name, "channel": "facebook",
                 "ad_spend": spend, "attributed_revenue": 0}
                for campaign_id, name, spend in self.marketing.get(period, [])
            ]
            return QueryResult("marketing", self.MKT_COLUMNS, rows, len(rows), 1.0)
        rows = [
            {"period": period, "campaign_id": campaign_id, "reconciled_revenue": revenue}
            for campaign_id, revenue in self.sales.get(period, [])
        ]
        return QueryResult("sales", self.SALES_COLUMNS, rows, len(rows), 1.0)


TREND_CONNECTOR_DATA = (
    # fb_1 chạy 08, 09; gg_1 chạy 09, 10. Sales thiếu gg_1 tháng 9 → doanh thu đối soát 0.
    {"2026-08": [("fb_1", "FB A", 100)], "2026-09": [("fb_1", "FB A", 120), ("gg_1", "GG B", 80)],
     "2026-10": [("gg_1", "GG B", 90)]},
    {"2026-08": [("fb_1", 250)], "2026-09": [("fb_1", 240)], "2026-10": [("gg_1", 45)]},
)


@pytest.mark.parametrize(
    ("question", "analysis", "summary"),
    [
        (
            "Cho tôi chuỗi chi phí quảng cáo từ tháng 8 đến tháng 10/2026.",
            {"status": "ready", "intent": "trend_analysis", "metrics": ["ad_spend"], "domains": ["marketing"]},
            "Chi phí quảng cáo các kỳ 2026-08 → 2026-09 → 2026-10:\n"
            "- Tổng: 100 → 200 → 90 VND\n"
            "- FB A (fb_1): 100 → 120 → – VND\n"
            "- GG B (gg_1): – → 80 → 90 VND",
        ),
        (
            "Cho tôi chuỗi Reconciled ROAS từ tháng 8 đến tháng 10/2026.",
            {"status": "ready", "intent": "trend_analysis", "metrics": ["reconciled_roas"], "domains": ["marketing", "sales"]},
            # 09: fb_1 240 / 120 = 2.00, gg_1 không có Sales → 0.00, tổng 240 / 200 = 1.20; 10: gg_1 45 / 90 = 0.50.
            "Reconciled ROAS các kỳ 2026-08 → 2026-09 → 2026-10:\n"
            "- Tổng: 2.50 → 1.20 → 0.50 lần\n"
            "- FB A (fb_1): 2.50 → 2.00 → – lần\n"
            "- GG B (gg_1): – → 0.00 → 0.50 lần",
        ),
    ],
    ids=["ad_spend_3_months", "reconciled_roas_3_months"],
)
async def test_trend_analysis_runtime_end_to_end_with_real_registry(question, analysis, summary):
    """Kiểm tra trend_analysis bật runtime: Planner + registry thật → plan 1 query / domain / kỳ → Gate 1 chạy
    từng kỳ → draft render tất định → Gate 2 chặn lời sửa lệch số (422) → approve lời đúng → published kèm trend_table."""
    from src.services.metric_evidence import build_trend_table
    from src.services.ticket_service import LlmPlanner
    from src.services.trend_report import render_trend_summary

    service = TicketService(
        InMemoryTicketRepository(), LlmPlanner(_classifier_llm(analysis)), report_reviser=FakeReviser(), now=_clock(),
    )
    record = await service.create(TicketCreate(question=question), MGR)
    ticket_id = record.ticket.ticket_id
    assert record.ticket.status == "awaiting_plan_approval"
    plan = service.get_plan(ticket_id, ANA)
    periods = ["2026-08", "2026-09", "2026-10"]
    assert plan.operations[-1].op == "trend_analysis"
    assert plan.operations[-1].args == {"metric": analysis["metrics"][0], "periods": periods}
    assert sorted((query.domain, query.period) for query in plan.queries) == sorted(
        (domain, period) for domain in analysis["domains"] for period in periods
    )

    # Gate 1: mỗi domain × kỳ chạy 1 query riêng
    connector = PeriodConnector(*TREND_CONNECTOR_DATA)
    record = await service.decide_plan(ticket_id, APPROVE, ANA, connector)
    assert record.ticket.status == "awaiting_report_review"
    assert len(connector.calls) == len(plan.queries)
    draft = record.draft_report
    table = build_trend_table(plan, draft.evidence.domain_results)
    assert draft.summary_text == render_trend_summary(table)
    assert draft.summary_text == summary
    assert draft.evidence.trend_table == table
    assert draft.evidence.metric_table is None
    assert draft.evidence.checks.number == "pass"

    # Gate 2: điền số vào chỗ "–" → 422, ticket giữ nguyên
    wrong = summary.replace("→ – VND", "→ 0 VND").replace("→ – lần", "→ 0.00 lần")
    with pytest.raises(InvalidTicketRequestError, match="does not match"):
        await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=wrong), ANA)
    assert service.get(ticket_id, ANA).ticket.status == "awaiting_report_review"

    # Gate 2: đúng lời render → publish, trend_table copy sang report
    record = await service.decide_report(ticket_id, ReportDecision(action="approve", revision=1, edited_summary=summary), ANA)
    assert record.ticket.status == "published"
    assert record.published_report.summary_text == summary
    assert record.published_report.trend_table == table
    assert record.published_report.metric_table is None


# ----- revise -----

REVISE = PlanDecision(action="revise", revision=1, feedback="Chỉ lấy kênh tiktok")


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
    ("outcome", "code", "suggestions"),
    [
        (needs_clarification, "needs_clarification", [*SUGGESTIONS, *PLAN_REVISE_EXAMPLES]),
        (unsupported, "unsupported", PLAN_REVISE_EXAMPLES),
    ],
)
async def test_gate1_revise_refused_keeps_current_plan(outcome, code, suggestions):
    """Kiểm tra feedback mơ hồ / ngoài phạm vi → PlanRevisionError (route 422) kèm lý do + mẫu, ticket không đổi gì.

    Chip của Planner giữ trước, mẫu feedback theo sau; `unsupported` cũng có mẫu để UI hiện chip.
    """
    service = _service(ready(), outcome())
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id
    before = service.store[ticket_id]
    plan, ticket = before.plan, before.ticket

    with pytest.raises(PlanRevisionError) as exc:
        await service.decide_plan(ticket_id, REVISE, ANA, FakeConnector())
    assert (exc.value.error.code, exc.value.error.suggestions) == (code, suggestions)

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
    assert not set(PLAN_REVISE_EXAMPLES) & set(exc.value.error.suggestions or [])  # mẫu chỉ ở Gate 1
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
    """Kiểm tra mẫu `low_ratio = 0.8` chỉ có khi plan là UC03 (flag_roas_gap), không trùng chip."""
    service = _service(ready(), needs_clarification())
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id
    _set_last_op(service, ticket_id, last_op)

    with pytest.raises(PlanRevisionError) as exc:
        await service.decide_plan(ticket_id, REVISE, ANA, FakeConnector())
    suggestions = exc.value.error.suggestions
    assert (UC03_REVISE_EXAMPLES[0] in suggestions) is expect_uc03
    assert len(suggestions) == len(set(suggestions))  # UI dùng chip làm key


async def test_gate1_revise_keeps_planner_chip_without_duplicate():
    """Kiểm tra Planner đã gợi ý trùng 1 mẫu → chip chỉ xuất hiện 1 lần, ở vị trí của Planner."""
    error = Error(code="needs_clarification", message="Kênh nào?", suggestions=["Chỉ lấy TikTok", "Chỉ lấy Shopee"])
    service = _service(ready(), PlanBuildResult(status=PlannerStatus.NEEDS_CLARIFICATION, error=error))
    ticket_id = (await service.create(TicketCreate(question=QUESTION), MGR)).ticket.ticket_id

    with pytest.raises(PlanRevisionError) as exc:
        await service.decide_plan(ticket_id, REVISE, ANA, FakeConnector())
    assert exc.value.error.suggestions == ["Chỉ lấy TikTok", "Chỉ lấy Shopee", *PLAN_REVISE_EXAMPLES[1:]]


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


class CountingRepository(InMemoryTicketRepository):
    """Repository giả đếm số lần `save`: store bền (Postgres) chỉ thấy thay đổi qua `save`."""

    def __init__(self):
        super().__init__()
        self.saves = 0

    def save(self, record):
        self.saves += 1
        super().save(record)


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
MATCH_AD_SPEND = {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"}


def _scripted_llm(*responses):
    """Trả lần lượt các JSON cho sẵn (classify, verifier, ...) như LLM thật."""
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    queue = iter(responses)
    return RunnableLambda(lambda _: AIMessage(content=json.dumps(next(queue))))


def _proposal_service(*responses):
    from src.services.ticket_service import LlmPlanner

    return TicketService(InMemoryTicketRepository(), LlmPlanner(_scripted_llm(*responses)), now=_clock())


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

CONFIRM = ClarificationAnswer(confirm=True)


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


# ----- #133: bấm chip mang giá trị → đủ slot → Gate 1 -----

_ASK_PERIOD = {"status": "needs_clarification", "suggestions": ["Cung cấp kỳ chính, kèm năm."]}
_ASK_METRIC = {"status": "needs_clarification", "suggestions": ["Xác nhận một chỉ số thực tế cần lấy trong kỳ."]}


def _asks_period(metric: str, domains: list[str]) -> dict:
    return {**_ASK_PERIOD, "intent": "query_metric", "metrics": [metric], "domains": domains}


def _ready(metric: str, domains: list[str], **extra) -> dict:
    return {"status": "ready", "intent": "query_metric", "metrics": [metric], "domains": domains, **extra}


def _match(metric: str) -> dict:
    return {"verdict": "match", "metric": metric, "quote": None}


def _scripted_planner_service(*responses: dict) -> TicketService:
    """Build a service whose real Planner reads scripted classifier / verifier outputs in order."""
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    from src.services.ticket_service import LlmPlanner

    outputs = iter(responses)
    llm = RunnableLambda(lambda _: AIMessage(content=json.dumps(next(outputs))))
    return TicketService(InMemoryTicketRepository(), LlmPlanner(llm), report_reviser=FakeReviser(), now=_clock())


_VALUE_CHIP_FLOWS = [
    pytest.param(
        "ROAS bao nhiêu?",
        [
            _ASK_PERIOD,
            _asks_period("reported_roas", ["marketing"]),
            _ready("reported_roas", ["marketing"]), _match("reported_roas"),
        ],
        [
            (["Dùng ROAS đối soát.", "Dùng ROAS báo cáo."], "Dùng ROAS báo cáo."),
            (["Tháng 11/2026", "Tháng 10/2026", "Tháng 9/2026"], "Tháng 11/2026"),
        ],
        "reported_roas", "2026-11",
        id="roas_metric_then_period",
    ),
    pytest.param(
        "Chi phí quảng cáo là bao nhiêu?",
        [_asks_period("ad_spend", ["marketing"]), _ready("ad_spend", ["marketing"]), _match("ad_spend")],
        [(["Tháng 11/2026", "Tháng 10/2026", "Tháng 9/2026"], "Tháng 11/2026")],
        "ad_spend", "2026-11",
        id="ad_spend_period",
    ),
    pytest.param(
        "Tháng 10 thế nào?",
        [
            _ASK_METRIC,
            _asks_period("ad_spend", ["marketing"]),
            _ready("ad_spend", ["marketing"]), _match("ad_spend"),
        ],
        [
            ([
                "Dùng chi phí quảng cáo.", "Dùng doanh thu quy gán quảng cáo.", "Dùng doanh thu đối soát.",
                "Dùng ROAS báo cáo.", "Dùng ROAS đối soát.",
            ], "Dùng chi phí quảng cáo."),
            (["Tháng 10/2026"], "Tháng 10/2026"),
        ],
        "ad_spend", "2026-10",
        id="bare_month_metric_then_year",
    ),
    pytest.param(
        "Chi phí quảng cáo kênh Email tháng 10/2026",
        [
            _ready("ad_spend", ["marketing"], filters={"channels": ["email"]}),
            {"verdict": "other_metric", "metric": "ad_spend", "quote": None},
            _ready("ad_spend", ["marketing"], filters={"channels": ["email"]}), _match("ad_spend"),
        ],
        [(["Dùng chi phí quảng cáo."], "Dùng chi phí quảng cáo.")],
        "ad_spend", "2026-10",
        id="verifier_other_metric_same_as_planner",
    ),
]


@pytest.mark.real_coverage
@pytest.mark.parametrize(("question", "responses", "turns", "metric", "period"), _VALUE_CHIP_FLOWS)
async def test_value_chip_click_reaches_plan_approval(question, responses, turns, metric, period):
    """Kiểm tra mỗi lượt hiện đúng chip giá trị; bấm chip → lượt cuối ra plan đúng metric / kỳ."""
    service = _scripted_planner_service(*responses)
    record = await service.create(TicketCreate(question=question), MGR)
    ticket_id = record.ticket.ticket_id

    for chips, choice in turns:
        assert record.ticket.status == "needs_clarification"
        assert record.error.suggestions == chips
        assert record.error.proposal is None
        record = await service.clarify(ticket_id, ClarificationAnswer(choice=choice), MGR)

    assert record.ticket.status == "awaiting_plan_approval"
    plan = service.get_plan(ticket_id, ANA)
    assert plan.operations[-1].op == "query_metric"
    assert plan.operations[-1].args["metric"] == metric
    assert {query.period for query in plan.queries} == {period}


@pytest.mark.real_coverage
async def test_each_value_chip_click_counts_one_clarification():
    """Kiểm tra mỗi lần bấm chip tính đúng 1 lượt clarifications và nối đúng 1 dòng vào câu cho Planner."""
    service = _scripted_planner_service(
        _ASK_PERIOD,
        _asks_period("reported_roas", ["marketing"]),
        _ready("reported_roas", ["marketing"]), _match("reported_roas"),
    )
    ticket_id = (await service.create(TicketCreate(question="ROAS bao nhiêu?"), MGR)).ticket.ticket_id

    record = await service.clarify(ticket_id, ClarificationAnswer(choice="Dùng ROAS báo cáo."), MGR)
    assert record.ticket.status == "needs_clarification"
    assert record.clarifications == ["Dùng ROAS báo cáo."]

    record = await service.clarify(ticket_id, ClarificationAnswer(choice="Tháng 11/2026"), MGR)
    assert record.ticket.status == "awaiting_plan_approval"
    assert record.clarifications == ["Dùng ROAS báo cáo.", "Tháng 11/2026"]
    assert len(record.clarifications) < ticket_service.MAX_CLARIFICATIONS
    assert record.ticket.question == "ROAS bao nhiêu?"  # câu Manager gõ giữ nguyên


# ----- #127: chip kênh mang giá trị — bấm chip qua service → Planner đọc ra phạm vi kênh, không hỏi lại -----

TRU_QUESTION = "Chi phí quảng cáo tháng 10/2026 tru gg ra"
# LLM đọc ngược "tru gg ra" thành chỉ lấy Google → guard kênh không tin, hỏi lại; chiều kênh mâu thuẫn → không proposal
# (không gọi verifier), chỉ chip.
TRU_MISREAD = {
    "status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
    "filters": {"period_start": "2026-10-01", "period_end": "2026-11-01", "channels": ["Google"],
                "exclude_channels": None},
    "suggestions": [],
}


@pytest.mark.parametrize(
    ("chip", "channels", "excluded"),
    [("Không tính Google", None, ["google"]), ("Tất cả kênh", None, None)],
    ids=["exclude_google", "all_channels"],
)
async def test_clicking_channel_chip_reaches_plan_approval(chip, channels, excluded):
    """Kiểm tra vòng bấm chip: hỏi lại có chip → gửi đúng 1 chip → awaiting_plan_approval, kênh theo chip.

    Lượt 2 LLM vẫn đọc ngược (channels=[Google]) nhưng chip Manager bấm thắng; clarifications giữ dòng chip.
    """
    service = _proposal_service(TRU_MISREAD, MATCH_AD_SPEND, TRU_MISREAD, MATCH_AD_SPEND)
    record = await service.create(TicketCreate(question=TRU_QUESTION), MGR)
    assert record.ticket.status == "needs_clarification"
    assert chip in record.error.suggestions

    record = await service.clarify(record.ticket.ticket_id, ClarificationAnswer(choice=chip), MGR)

    assert record.ticket.status == "awaiting_plan_approval"
    assert (record.plan.params.channels, record.plan.params.exclude_channels) == (channels, excluded)
    assert record.clarifications == [chip]
    assert record.error is None


async def test_tru_include_misread_keeps_llm_reading_chip():
    """Kiểm tra "tru gg ra" bị LLM đọc ngược (channels=[Google]) → không proposal, chip "Chỉ lấy Google" vẫn đứng đầu.

    Chiều kênh mâu thuẫn → không dựng ứng viên, không gọi verifier: LLM giả chỉ trả lượt classify.
    """
    service = _proposal_service(TRU_MISREAD)
    record = await service.create(TicketCreate(question=TRU_QUESTION), MGR)

    assert record.ticket.status == "needs_clarification"
    assert record.error.proposal is None and record.pending_plan is None
    assert record.error.suggestions == ["Chỉ lấy Google", "Không tính Google", "Tất cả kênh"]


async def test_last_clarification_turn_keeps_llm_reading_chip():
    """Kiểm tra "tru gg ra" đọc ngược qua mọi lượt làm rõ: không lượt nào có proposal, chip theo cách hiểu LLM vẫn còn.

    Chiều kênh mâu thuẫn → không có ứng viên, không gọi verifier → LLM giả chỉ trả lượt classify.
    """
    from src.services.ticket_service import MAX_CLARIFICATIONS

    service = _proposal_service(*[TRU_MISREAD] * (MAX_CLARIFICATIONS + 1))
    record = await service.create(TicketCreate(question=TRU_QUESTION), MGR)
    for turn in range(MAX_CLARIFICATIONS):
        assert record.error.proposal is None and record.pending_plan is None
        assert record.error.suggestions == ["Chỉ lấy Google", "Không tính Google", "Tất cả kênh"]
        record = await service.clarify(record.ticket.ticket_id, ClarificationAnswer(choice=f"ý tôi là vậy {turn}"), MGR)

    assert record.ticket.status == "needs_clarification"
    assert record.error.proposal is None
    assert (record.pending_plan, record.pending_bindings) == (None, {})
    assert record.error.suggestions == ["Chỉ lấy Google", "Không tính Google", "Tất cả kênh"]


async def test_llm_gets_folded_question_but_ticket_keeps_original():
    """Kiểm tra bấm chip: Planner và verifier nhận câu 1 dòng đã viết lại; ticket.question / clarifications giữ nguyên.

    Lượt tạo ticket chưa có chip → LLM nhận đúng câu gốc (chỉ normalize "gg" → "Google"), như develop.
    """
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    from src.services.ticket_service import LlmPlanner

    sent = []
    # Lượt tạo: chiều kênh mâu thuẫn → không proposal, không gọi verifier. Lượt chip: chip thắng → READY → verifier.
    queue = iter([TRU_MISREAD, TRU_MISREAD, MATCH_AD_SPEND])

    def reply(messages):
        payload = json.loads(messages[-1].content)
        sent.append(payload.get("ticket", payload))
        return AIMessage(content=json.dumps(next(queue)))

    service = TicketService(InMemoryTicketRepository(), LlmPlanner(RunnableLambda(reply)), now=_clock())
    record = await service.create(TicketCreate(question=TRU_QUESTION), MGR)
    record = await service.clarify(record.ticket.ticket_id, ClarificationAnswer(choice="Không tính Google"), MGR)

    assert [("planner_metric" in payload, payload["question"]) for payload in sent] == [
        (False, "Chi phí quảng cáo tháng 10/2026 không tính Google"),  # "tru gg" gửi LLM dạng loại trừ
        (False, "Chi phí quảng cáo tháng 10/2026, không tính Google"),
        (True, "Chi phí quảng cáo tháng 10/2026, không tính Google"),
    ]
    assert record.ticket.status == "awaiting_plan_approval"
    assert (record.ticket.question, record.clarifications) == (TRU_QUESTION, ["Không tính Google"])
    assert record.plan.params.exclude_channels == ["google"]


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


# ----- #133: đủ slot mà LLM vẫn hỏi lại → proposal dựng từ slot code đọc (luồng #124) -----

_UNCLEAR = {"verdict": "unclear", "metric": None, "quote": None}

_SLOT_PROPOSAL_FLOWS = [
    pytest.param(
        "Chi phí quảng cáo là bao nhiêu?",
        [
            _asks_period("ad_spend", ["marketing"]),
            _asks_period("ad_spend", ["marketing"]),  # đo LLM thật: bấm chip kỳ xong vẫn hỏi kỳ
            _match("ad_spend"),  # verifier chạy trên ứng viên đề xuất
        ],
        ["Tháng 11/2026"],
        "ad_spend", "2026-11",
        id="ad_spend_after_period_chip",
    ),
    pytest.param(
        "ROAS bao nhiêu?",
        [
            _ASK_PERIOD,
            _asks_period("reported_roas", ["marketing"]),
            _asks_period("reported_roas", ["marketing"]),
            _match("reported_roas"),
        ],
        ["Dùng ROAS báo cáo.", "Tháng 11/2026"],
        "reported_roas", "2026-11",
        id="roas_after_metric_and_period_chips",
    ),
]


@pytest.mark.real_coverage
@pytest.mark.parametrize(("question", "responses", "choices", "metric", "period"), _SLOT_PROPOSAL_FLOWS)
async def test_llm_still_asking_with_full_slots_gets_confirmable_proposal(question, responses, choices, metric, period):
    """Kiểm tra bấm đủ chip mà LLM vẫn hỏi lại → error.proposal từ slot code đọc → [Đúng] → Gate 1 đúng metric / kỳ."""
    service = _scripted_planner_service(*responses)
    record = await service.create(TicketCreate(question=question), MGR)
    ticket_id = record.ticket.ticket_id
    for choice in choices:
        assert record.error.proposal is None
        record = await service.clarify(ticket_id, ClarificationAnswer(choice=choice), MGR)

    assert record.ticket.status == "needs_clarification"
    assert record.error.proposal is not None
    assert record.error.proposal.slots.metric == metric

    record = await service.clarify(ticket_id, CONFIRM, MGR)  # không còn phản hồi LLM nào: gọi thêm là StopIteration

    assert record.ticket.status == "awaiting_plan_approval"
    plan = service.get_plan(ticket_id, ANA)
    assert plan.operations[-1].args["metric"] == metric
    assert {query.period for query in plan.queries} == {period}
    assert (plan.params.channels, plan.params.exclude_channels) == (None, None)


@pytest.mark.real_coverage
@pytest.mark.parametrize(
    ("question", "verifier"),
    [
        pytest.param("Chi phí quảng cáo kênh Google là bao nhiêu?", None, id="channel_named"),
        pytest.param("Chi phí quảng cáo so với tháng trước là bao nhiêu?", None, id="comparison_word"),
        pytest.param("Chi phí quảng cáo là bao nhiêu?", _UNCLEAR, id="verifier_rejects_candidate"),
    ],
)
async def test_full_slots_without_safe_proposal_keep_llm_ask_back(question, verifier):
    """Kiểm tra câu có kênh / từ so sánh, hoặc verifier bác ứng viên → không proposal, giữ lời hỏi lại của LLM."""
    responses = [_asks_period("ad_spend", ["marketing"]), _asks_period("ad_spend", ["marketing"])]
    service = _scripted_planner_service(*responses, *([verifier] if verifier else []))
    ticket_id = (await service.create(TicketCreate(question=question), MGR)).ticket.ticket_id

    record = await service.clarify(ticket_id, ClarificationAnswer(choice="Tháng 11/2026"), MGR)

    assert record.ticket.status == "needs_clarification"
    assert record.error.proposal is None
    assert record.error.suggestions == _ASK_PERIOD["suggestions"]
    assert (record.plan, record.pending_plan) == (None, None)
