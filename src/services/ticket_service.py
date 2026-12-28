"""Vòng đời ticket qua 2 cổng duyệt (docs/api_contract.md mục 2–5), tách khỏi HTTP.

Route chỉ lo auth + map exception → HTTP code; mọi chuyển trạng thái nằm ở đây:

    POST /tickets ──Planner──▶ needs_clarification | unsupported | awaiting_plan_approval
    /clarification ──Planner──▶ (như trên)
    Gate 1 revise ──Planner──▶ awaiting_plan_approval (revision + 1, plan cũ superseded) | 422
    Gate 1 approve ──execute_plan──▶ awaiting_report_review (có DraftReport) | failed
    Gate 2 revise ──regenerate_report──▶ awaiting_report_review (draft revision + 1)
                  └─requires_replan──▶ như Gate 1 revise (plan revision + 1, bỏ draft) | 422
    Gate 2 approve ──────────────▶ published (có PublishedReport)
    reject (2 cổng) ─────────────▶ rejected (lý do ở ticket.feedback)

Phụ thuộc inject qua constructor / tham số (Planner, ReportBuilder, Connector, đồng hồ)
→ test chạy đủ luồng không cần LLM, DB hay HTTP.

Thứ tự kiểm của mọi endpoint Analyst: 404 → 409 (chưa có plan) → 403 RBAC → 409 (sai
trạng thái / revision) → 422 (body hợp schema nhưng sai so với state). RBAC trước 409
revision để Analyst thiếu quyền không dò được gì về plan.
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from uuid import uuid4

from src.agents.plan_builder import (
    PlanBuildResult,
)
from src.agents.planner import PlannerTicket, forget_question
from src.agents.query_registry import Domain
from src.agents.rag_sql import RagSqlDrafter
from src.agents.typed_answers import as_pressed
from src.agents.whole_question import join_answers
from src.models.schemas import (
    ClarificationAnswer,
    DomainResult,
    DraftReport,
    Error,
    OperationType,
    PlanDecision,
    PlannerStatus,
    PublishedReport,
    QueryKind,
    QueryPlan,
    QueryPlanStatus,
    ReportDecision,
    Ticket,
    TicketCreate,
    TicketStatus,
    TicketView,
)
from src.services.business_insights import (
    BusinessInsightService,
)
from src.services.chart_selection import ChartSelector
from src.services.executor import (
    Connector,
    ForbiddenDomainsError,
    execute_plan,
)
from src.services.metric_evidence import metric_operation
from src.services.pipeline_monitor import MONITOR, inspect_output
from src.services.reconciled_report_builder import ReconciledReportBuilder
from src.services.reconciliation import ReconciliationEngine
from src.services.report_builder import DOMAIN_LABELS, ReportBuilder
from src.services.report_builder_adapter import ReportBuilderAdapter
from src.services.report_generator import InvalidEvidenceError
from src.services.revise_examples import revise_examples
from src.services.ticket_adapters import REPHRASE_SUGGESTION as REPHRASE_SUGGESTION
from src.services.ticket_adapters import LlmPlanner as LlmPlanner
from src.services.ticket_adapters import LlmReportReviser as LlmReportReviser
from src.services.ticket_adapters import Planner as Planner
from src.services.ticket_adapters import ReportReviser as ReportReviser
from src.services.ticket_adapters import Viewer as Viewer
from src.services.ticket_adapters import _ground_edited_summary as _ground_edited_summary
from src.services.ticket_adapters import _knowledge_scope as _knowledge_scope
from src.services.ticket_adapters import _plan_revise_suggestions as _plan_revise_suggestions
from src.services.ticket_adapters import _value_errors_only as _value_errors_only
from src.services.ticket_adapters import _without_proposal as _without_proposal
from src.services.ticket_errors import (  # re-export: ticket_service.py is the facade
    InvalidTicketRequestError as InvalidTicketRequestError,
)
from src.services.ticket_errors import PlanRevisionError as PlanRevisionError
from src.services.ticket_errors import ReportRevisionError as ReportRevisionError
from src.services.ticket_errors import RevisionRefusedError as RevisionRefusedError
from src.services.ticket_errors import TicketConflictError as TicketConflictError
from src.services.ticket_errors import TicketNotFoundError as TicketNotFoundError
from src.services.ticket_errors import TicketServiceError as TicketServiceError
from src.services.ticket_insights import TicketInsightsMixin, insight_gate
from src.services.ticket_records import (  # re-export: ticket_service.py is the facade
    InMemoryTicketRepository as InMemoryTicketRepository,
)
from src.services.ticket_records import TicketRecord as TicketRecord
from src.services.ticket_records import TicketRepository as TicketRepository
from src.services.ticket_records import _with
from src.services.ticket_reuse import TicketReuseMixin, report_context

logger = logging.getLogger("ai20k.tickets")

PLANNER_QUESTION_MAX = 2000  # = PlannerTicket.question max_length
# Số lượt /clarification tối đa mỗi ticket; lượt sau → 409, không gọi Planner (chặn vòng hỏi lại vô hạn — LLM10).
MAX_CLARIFICATIONS = 3
CLARIFICATION_LIMIT_MESSAGE = f"Đã làm rõ {MAX_CLARIFICATIONS} lần, hãy tạo ticket mới với câu hỏi đầy đủ"
NO_PROPOSAL_MESSAGE = "Không có đề xuất để xác nhận"
CONFIRM_PREFIX = "Xác nhận: "  # dòng ghi vào clarifications khi Manager bấm [Đúng] (#120)


REPORT_REVISE_SUGGESTIONS = [
    "Viết ngắn gọn hơn",
    "Dùng ngôn ngữ dễ hiểu, ít thuật ngữ",
    "Trình bày dạng bảng",
]

# Lời tóm tắt của các loại plan này phải đúng bản render tất định (`_ground_edited_summary`) → không sửa tay được.
LOCKED_SUMMARY_OPS = frozenset({
    OperationType.QUERY_METRIC,
    OperationType.RANK_METRIC,
    OperationType.FILTER_METRIC,
    OperationType.TREND_ANALYSIS,
    OperationType.COMPARE_PERIOD,
})
LOCKED_SUMMARY_MESSAGE = "Lời báo cáo này cố định theo số liệu nên không viết lại được; hãy nêu dữ liệu cần đổi (kỳ, kênh, chỉ số)."


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _denied_domains(viewer: Viewer, plan: QueryPlan) -> list[Domain]:
    return [domain for domain in plan.domains if domain not in viewer.domains]


def _labels(domains: Iterable[Domain]) -> str:
    return ", ".join(DOMAIN_LABELS[domain] for domain in domains)


def _asked(record: TicketRecord) -> PlannerTicket:
    """Câu hỏi + mọi câu trả lời của Manager, đúng bản đã đưa cho Planner."""
    question = join_answers(record.ticket.question, record.clarifications)
    return PlannerTicket(question=question, grain=record.ticket.grain, period_hint=record.ticket.period_hint)


async def _forget_reading(record: TicketRecord) -> None:
    """Analyst sửa / từ chối plan của câu này → tháng khác hỏi lại thì để LLM đọc lại từ đầu."""
    try:
        ticket = _asked(record)
    except ValueError:  # thêm dòng "Xác nhận: …" mà quá dài cho Planner: câu đó cũng chưa từng được nhớ
        return
    await forget_question(ticket)


def _log_decision(gate: str, record: TicketRecord, action: str, viewer: Viewer) -> None:
    # Sự kiện chấm pilot (#43 mục 4): chỉ id / role / action / status, KHÔNG feedback / câu hỏi / SQL / số.
    logger.info(
        "%s decision id=%s by=%s role=%s action=%s status=%s",
        gate, record.ticket.ticket_id, viewer.user_id, viewer.role, action, record.ticket.status,
    )


_GRAIN_ERROR_MESSAGE = "Dữ liệu 2 domain không ghép được theo kỳ × campaign. Analyst cần sửa kế hoạch."
# Lý do lỗi dữ liệu của nhánh INT-02 (MetricEvidenceError trong metric_evidence.py) → lời nhắn đúng nguyên nhân.
_METRIC_DATA_ERRORS = {
    "duplicate_row": "Dữ liệu trả về có campaign bị lặp trong cùng kỳ. Analyst cần sửa kế hoạch.",
    "period_mismatch": "Dữ liệu trả về có dòng không thuộc kỳ của kế hoạch. Analyst cần sửa kế hoạch.",
    "negative_spend": "Dữ liệu trả về có chi phí quảng cáo âm. Analyst cần kiểm tra nguồn hoặc sửa kế hoạch.",
}


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class TicketService(TicketInsightsMixin, TicketReuseMixin):
    """Điều phối Ticket → Planner → Gate 1 → Executor → ReportBuilder → Gate 2.

    Pattern: service layer + dependency injection (Planner / ReportBuilder là Protocol).

    Args:
        store: `TicketRepository` (vd `InMemoryTicketRepository()`); mọi đường ghi đi qua `store.save`.
        planner: Planner thật hoặc giả.
        report_builder: `None` dùng writer UC03 với engine C và giữ builder C cho các plan khác.
        report_reviser: Tạo lại draft ở Gate 2 revise; `None` = `LlmReportReviser()` (provider thật).
        business_insights: Sinh Business Insights cho draft sau Gate 1 (#146); `None` = tắt.
        now: Đồng hồ; test truyền đồng hồ giả để `created_at` xác định.
        locks: Khóa theo `ticket_id`; phải sống cùng `store` (route tạo service mỗi request
            nên truyền dict cấp module vào, không thì mỗi request 1 khóa riêng = không khóa).
    """

    def __init__(
        self,
        store: TicketRepository,
        planner: Planner,
        *,
        report_builder: ReportBuilder | None = None,
        report_reviser: ReportReviser | None = None,
        chart_selector: ChartSelector | None = None,
        business_insights: BusinessInsightService | None = None,
        now: Callable[[], datetime] = _utc_now,
        locks: defaultdict[str, asyncio.Lock] | None = None,
        rag_sql: RagSqlDrafter | None = None,
    ):
        self.store = store
        self._planner = planner
        self._report_reviser = report_reviser if report_reviser is not None else LlmReportReviser()
        self._chart_selector = chart_selector
        # None = cờ BUSINESS_INSIGHTS_ENABLED tắt → không gọi LLM insight, draft không có business_insights.
        self._business_insights = business_insights
        self._report_builder = report_builder if report_builder is not None else ReportBuilderAdapter(
            ReconciliationEngine().reconcile, fallback=ReconciledReportBuilder(),
        )
        self._now = now
        # Khóa theo ticket: 2 Analyst bấm cùng lúc thì lượt sau thấy state mới → 409, không chạy query 2 lần.
        self._locks = locks if locks is not None else defaultdict(asyncio.Lock)
        # Tầng 5 (khung, cờ PLANNER_RAG_SQL): ticket unsupported → nháp SQL chờ Analyst; ticket không đổi.
        self._rag_sql = rag_sql

    # ----- đọc -----

    def view(self, record: TicketRecord, viewer: Viewer) -> TicketView:
        """Cắt `TicketRecord` theo quyền xem (contract mục 5 › Quyền xem).

        Returns:
            Manager: chỉ `ticket`, `published_report`, `error`. Analyst thiếu ≥ 1 domain của plan:
            như Manager (không lộ SQL / số). Analyst đủ quyền: thêm `plan`, và `draft_report`
            khi `awaiting_report_review`.
        """
        published = record.published_report if record.ticket.status == "published" else None
        # Câu làm rõ là chữ Manager gõ (không lộ SQL / số) → mọi role đều thấy, để Analyst hiểu vì sao plan lệch câu gốc.
        clarifications = list(record.clarifications)
        full_access = viewer.role == "analyst" and (record.plan is None or not _denied_domains(viewer, record.plan))
        if not full_access:
            return TicketView(
                ticket=record.ticket, published_report=published, error=record.error, clarifications=clarifications,
                report_context=report_context(record) if published else None,
            )
        draft = record.draft_report if record.ticket.status == "awaiting_report_review" else None
        return TicketView(
            ticket=record.ticket, plan=record.plan, draft_report=draft, published_report=published, error=record.error,
            clarifications=clarifications, insight_gate=insight_gate(draft),
            report_context=report_context(record) if draft or published else None,
            previous_report=record.previous_report if draft else None,
        )

    def get(self, ticket_id: str, viewer: Viewer) -> TicketRecord:
        """Lấy 1 ticket theo quyền xem.

        Raises:
            TicketNotFoundError: Không tồn tại, hoặc Manager xem ticket người khác.
        """
        record = self.store.get(ticket_id)
        if record is None or (viewer.role != "analyst" and record.ticket.created_by != viewer.user_id):
            raise TicketNotFoundError("Không tìm thấy ticket")
        return record

    def tickets_json(self, viewer: Viewer, status: TicketStatus | None = None) -> bytes:
        """Viết danh sách `TicketView` thành JSON, ticket mới tạo trước; Manager chỉ thấy ticket mình tạo.

        Sort theo thứ tự chèn, không theo `created_at`: trên Windows 2 ticket tạo sát nhau
        có thể trùng timestamp.
        """
        views = self.store.list_written(
            f"{viewer.role}:{','.join(sorted(viewer.domains))}",  # đúng những gì `view` xét ở người xem
            lambda record: self.view(record, viewer).model_dump_json(by_alias=True).encode(),
            created_by=None if viewer.role == "analyst" else viewer.user_id,
            status=status,
        )
        return b"[" + b",".join(views) + b"]"

    def get_plan(self, ticket_id: str, viewer: Viewer) -> QueryPlan:
        """Trả plan hiện tại cho Analyst sau khi kiểm RBAC (contract mục 1 #15).

        Raises:
            TicketNotFoundError: Ticket không tồn tại.
            TicketConflictError: Ticket chưa có plan (needs_clarification / unsupported).
            ForbiddenDomainsError: Analyst thiếu ≥ 1 domain của plan (ticket giữ nguyên trạng thái).
        """
        record = self.get(ticket_id, viewer)
        return self._authorized_plan(record, viewer)

    # ----- Manager -----

    async def create(self, request: TicketCreate, viewer: Viewer, connector: Connector | None = None) -> TicketRecord:
        """Tạo ticket và chạy Planner đồng bộ; Planner lỗi thì không lưu gì.

        Có `connector` và câu này đã được duyệt, hoặc còn đang ở Analyst → dùng lại, không gọi Planner (ticket_reuse.py).

        Returns:
            Record ở `awaiting_plan_approval` (plan có thể `too_broad` + error), `needs_clarification`
            (error có `suggestions`) hoặc `unsupported`.

        Raises:
            PlannerError | PlanBuildError: Lỗi kỹ thuật của Planner, ticket không được lưu.
        """
        now = self._now()
        ticket = Ticket(
            ticket_id=str(uuid4()),
            created_by=viewer.user_id,
            question=request.question,
            status="awaiting_plan_approval",  # tạm, _apply_plan đặt status thật
            priority=request.priority,
            grain=request.grain,
            period_hint=request.period_hint,
            created_at=now,
            updated_at=now,
        )
        record = TicketRecord(ticket=ticket)
        async with self._asking(ticket, (), connector):
            if (found := await self._already_asked(record, connector)) is not None:
                if found is record:
                    self.store.save(record)
                return found
            built = await self._planner.plan(
                PlannerTicket(question=request.question, grain=request.grain, period_hint=request.period_hint),
                knowledge_scope=_knowledge_scope(viewer),
            )
            self._apply_plan(record, built, now)
            self.store.save(record)
        if record.ticket.status == "unsupported" and self._rag_sql is not None:
            await self._rag_sql.draft(request.question)
        logger.info("ticket created id=%s by=%s status=%s", ticket.ticket_id, viewer.user_id, record.ticket.status)
        return record

    async def clarify(
        self, ticket_id: str, answer: ClarificationAnswer, viewer: Viewer, connector: Connector | None = None
    ) -> TicketRecord:
        """Trả lời câu hỏi lại: xác nhận đề xuất, hoặc ghép câu trả lời rồi chạy lại Planner.

        Thứ tự kiểm: sai status → 409, đủ `MAX_CLARIFICATIONS` lượt → 409, rồi mới tới 2 nhánh:

        - `confirm = true` ([Đúng], #120): dựng plan từ `pending_plan` / `pending_bindings` đã lưu,
          **không gọi Planner / LLM** (nên không tính `LLM_DAILY_CAP`) → `awaiting_plan_approval`.
          Vẫn tính 1 lượt: `clarifications` thêm "Xác nhận: <proposal.interpretation>".
        - `choice` ("Chat thêm" hoặc chip): 1 chip trong `error.suggestions` hoặc câu Manager tự gõ
          (độ dài / ký tự ẩn đã chặn ở schema). Câu gõ nói đúng 1 nút vừa đưa ("đối soát đi") = bấm nút đó, và
          `clarifications` ghi chữ của nút; "ừ" cho 1 đề xuất = [Đúng] (agents/typed_answers.py). Ghép câu gốc + các lượt trước + `choice` rồi chạy
          lại Planner (`choice` tự nó là cả câu hỏi thì thay câu gốc: agents/whole_question.py); vẫn mơ hồ → `needs_clarification` với lựa chọn mới (proposal cũ bị bỏ).
        - Cả 2 nhánh: câu hỏi + các câu trả lời giống hệt 1 ticket đã duyệt → dùng lại; giống 1 ticket còn ở Analyst → trả
          ticket ĐÓ (khác `ticket_id`) và xoá ticket đang trả lời, vì Analyst chưa từng thấy nó (ticket_reuse.py).

        Raises:
            TicketNotFoundError: Không tồn tại / không phải ticket của Manager này.
            TicketConflictError: Ticket không ở `needs_clarification`, đã đủ `MAX_CLARIFICATIONS`
                lượt, hoặc `confirm` khi ticket không có đề xuất (cả 3 không gọi Planner / LLM,
                ticket không đổi).
            InvalidTicketRequestError: Câu ghép vượt 2000 ký tự.
        """
        async with self._locks[ticket_id]:
            record = self.get(ticket_id, viewer)
            if record.ticket.status != "needs_clarification" or record.error is None:
                raise TicketConflictError(f"Ticket đang ở {record.ticket.status}, không cần làm rõ")
            # Chặn trước khi gọi Planner: hỏi qua lại mãi vừa tốn LLM vừa là dấu hiệu câu gốc quá thiếu.
            if len(record.clarifications) >= MAX_CLARIFICATIONS:
                raise TicketConflictError(CLARIFICATION_LIMIT_MESSAGE)
            answer = as_pressed(answer, record.error, can_confirm=record.pending_plan is not None)
            if answer.confirm:
                self._confirm_proposal(record)
                async with self._asking(record.ticket, record.clarifications, connector):
                    return self._settle(record, await self._already_asked(record, connector) or record)
            if answer.choice is None:  # schema đã chặn (confirm=false → choice bắt buộc); phòng gọi trực tiếp
                raise InvalidTicketRequestError("Thiếu câu trả lời làm rõ")

            question = join_answers(record.ticket.question, [*record.clarifications, answer.choice])
            if len(question) > PLANNER_QUESTION_MAX:
                raise InvalidTicketRequestError("Câu hỏi sau khi làm rõ quá dài, hãy tạo ticket mới")
            async with self._asking(record.ticket, [*record.clarifications, answer.choice], connector):
                if (found := await self._already_asked(record, connector, [answer.choice])) is not None:
                    return self._settle(record, found)
                built = await self._planner.plan(
                    PlannerTicket(question=question, grain=record.ticket.grain, period_hint=record.ticket.period_hint),
                    knowledge_scope=_knowledge_scope(viewer),
                )
                record.clarifications.append(answer.choice)
                self._apply_plan(record, built, self._now())
                if len(record.clarifications) >= MAX_CLARIFICATIONS and record.pending_plan is not None:
                    # Lượt cuối: [Đúng] sẽ bị 409 giới hạn → không đưa ra đề xuất không bấm được.
                    record.error = _without_proposal(record.error)
                    record.pending_plan, record.pending_bindings = None, {}
                    logger.info("planner_proposal_dropped reason=clarification_limit id=%s", ticket_id)
                self.store.save(record)
            logger.info("ticket clarified id=%s status=%s", ticket_id, record.ticket.status)
            return record

    def _settle(self, record: TicketRecord, found: TicketRecord) -> TicketRecord:
        """Lưu ticket vừa trả lời; nó trùng 1 ticket đang chờ Analyst thì xoá nó, giữ ticket kia."""
        if found is record:
            self.store.save(record)
        else:
            self.store.delete(record.ticket.ticket_id)
        return found

    async def delete(self, ticket_id: str, viewer: Viewer) -> None:
        """Xoá hẳn 1 ticket (mọi trạng thái), cả khỏi hàng đợi của Analyst; không khôi phục được.

        Chạy trong lock của ticket: Planner / Gate đang xử lý thì chờ xong mới xoá, nên lượt `save` cuối của nó
        không làm ticket sống lại. Thao tác xếp hàng sau lượt xoá nhận `TicketNotFoundError`.

        Raises:
            TicketNotFoundError: Không tồn tại / không phải ticket của Manager này.
        """
        async with self._locks[ticket_id]:
            status = self.get(ticket_id, viewer).ticket.status
            self.store.delete(ticket_id)
            logger.info("ticket deleted id=%s by=%s status=%s", ticket_id, viewer.user_id, status)

    def _confirm_proposal(self, record: TicketRecord) -> None:
        """Đưa plan đề xuất đã lưu vào Gate 1 như 1 kết quả READY (không gọi Planner / LLM).

        Raises:
            TicketConflictError: Ticket không có `error.proposal` hoặc `pending_plan`; ticket không đổi.
            InvalidTicketRequestError: Câu ghép (câu gốc + các lượt + dòng "Xác nhận: …") vượt
                `PLANNER_QUESTION_MAX` — Gate 1 revise ghép đúng câu này; ticket không đổi.
        """
        proposal = record.error.proposal if record.error is not None else None
        if proposal is None or record.pending_plan is None:
            raise TicketConflictError(NO_PROPOSAL_MESSAGE)
        line = f"{CONFIRM_PREFIX}{proposal.interpretation}"
        if len("\n".join([record.ticket.question, *record.clarifications, line])) > PLANNER_QUESTION_MAX:
            raise InvalidTicketRequestError("Câu hỏi sau khi làm rõ quá dài, hãy tạo ticket mới")
        built = PlanBuildResult(
            status=PlannerStatus.READY, plan=record.pending_plan, bindings=record.pending_bindings,
        )
        record.clarifications.append(line)
        self._apply_plan(record, built, self._now())  # error = None, xóa pending_*
        logger.info("ticket_proposal_confirmed id=%s metric=%s", record.ticket.ticket_id, proposal.slots.metric)

    # ----- Gate 1 -----

    async def decide_plan(
        self, ticket_id: str, decision: PlanDecision, viewer: Viewer, connector: Connector
    ) -> TicketRecord:
        """Gate 1: approve → chạy query thật + dựng DraftReport; revise → plan mới; reject → `rejected`.

        Args:
            ticket_id: Ticket cần duyệt.
            decision: `{action, revision, confirmed_variants?, feedback?}`.
            viewer: Analyst đang bấm.
            connector: Connector read-only để chạy query (chỉ dùng khi approve).

        Returns:
            Record ở `awaiting_report_review`, `failed` (`source_error` / `grain_error`), `rejected`,
            hoặc `awaiting_plan_approval` với plan `revision + 1` (revise).

        Raises:
            TicketNotFoundError: Ticket không tồn tại.
            TicketConflictError: Chưa có plan; sai trạng thái (vd approve khi `failed` / plan `too_broad`);
                lệch `revision`.
            ForbiddenDomainsError: Thiếu quyền domain (kiểm lại vì plan có thể đổi sau lúc mở).
            InvalidTicketRequestError: `confirmed_variants` không khớp đúng các query biến thể.
            PlanRevisionError: Revise ra `needs_clarification` / `unsupported`; plan cũ giữ nguyên.
            PlannerError | PlanBuildError: Lỗi kỹ thuật khi revise; plan cũ giữ nguyên.
        """
        async with self._locks[ticket_id]:
            record = self.get(ticket_id, viewer)
            plan = self._authorized_plan(record, viewer)
            status = record.ticket.status
            if status not in ("awaiting_plan_approval", "failed"):
                raise TicketConflictError(f"Ticket đang ở {status}, không ở Gate 1")
            self._check_revision(decision.revision, plan.revision)

            if decision.action == "revise":
                await self._revise(record, plan, decision.feedback or "", with_examples=True)
                self.store.save(record)
                _log_decision("gate1", record, decision.action, viewer)
                return record
            if decision.action == "reject":
                self._reject(record, plan, decision.feedback)
                self.store.save(record)
                await _forget_reading(record)
                _log_decision("gate1", record, decision.action, viewer)
                return record

            if status == "failed":
                raise TicketConflictError("Plan đã chạy lỗi; chỉ được revise hoặc reject")
            if plan.status == QueryPlanStatus.TOO_BROAD:
                raise TicketConflictError("Plan quét quá nhiều dữ liệu; chỉ được revise hoặc reject")
            self._check_variants(plan, decision.confirmed_variants)

            # execute_plan gọi DB đồng bộ → chạy ở thread riêng để không chặn event loop.
            results = await asyncio.to_thread(execute_plan, plan, record.bindings, connector)
            self._apply_results(record, plan, results, viewer)
            if record.draft_report is not None:
                await self._finish_draft(record)
            self.store.save(record)
            _log_decision("gate1", record, decision.action, viewer)
            return record

    async def _finish_draft(self, record: TicketRecord) -> None:
        """Phần LLM của draft mới dựng: chọn biểu đồ, viết Business Insights (mỗi cái 1 cờ)."""
        if self._chart_selector is not None:
            record.draft_report.chart_choice = await self._chart_selector.select(
                record.ticket.question, record.draft_report.evidence,
            )
        if self._business_insights is not None:
            record.draft_report = await self._with_business_insights(record, record.draft_report)

    # ----- Gate 2 -----

    async def decide_report(self, ticket_id: str, decision: ReportDecision, viewer: Viewer) -> TicketRecord:
        """Gate 2: approve → `PublishedReport` (số copy từ evidence, đóng băng); revise → draft mới; reject → `rejected`.

        Returns:
            Record ở `published`, `rejected`, `awaiting_report_review` với draft `revision + 1` (revise),
            hoặc `awaiting_plan_approval` với plan `revision + 1` (revise mà feedback đòi đổi dữ liệu).

        Raises:
            TicketNotFoundError: Ticket không tồn tại.
            TicketConflictError: Chưa có plan; ticket không ở `awaiting_report_review`; lệch `revision`
                hoặc `report_revision`; draft không tạo lại được (evidence không đủ điều kiện).
            ForbiddenDomainsError: Thiếu quyền domain (DraftReport chứa số mọi domain của plan).
            InvalidTicketRequestError: Approve khi draft chưa có lời tóm tắt mà thiếu `edited_summary`,
                hoặc `edited_summary` không khớp số liệu (query / rank / filter / trend: phải đúng lời render
                từ evidence), hoặc còn Business Insight chưa xác minh (`insight_gate.blocking` > 0).
            RevisionRefusedError: Revise mà feedback mơ hồ (`ReportRevisionError`), hoặc đòi đổi dữ liệu
                nhưng Planner không hiểu (`PlanRevisionError`); ticket không đổi.
            ReportRegenerationError | PlannerError | PlanBuildError: Lỗi kỹ thuật khi revise; ticket không đổi.
        """
        async with self._locks[ticket_id]:
            record = self.get(ticket_id, viewer)
            plan = self._authorized_plan(record, viewer)
            draft = record.draft_report
            if record.ticket.status != "awaiting_report_review" or draft is None:
                raise TicketConflictError(f"Ticket đang ở {record.ticket.status}, chưa có báo cáo chờ duyệt")
            self._check_revision(decision.revision, draft.evidence.plan_revision)
            if draft.business_insights is not None and decision.report_revision is None:
                raise InvalidTicketRequestError("Báo cáo có Business Insights: cần gửi report_revision.")
            if decision.report_revision is not None and decision.report_revision != draft.revision:
                raise TicketConflictError(
                    f"Báo cáo đã đổi sang revision {draft.revision}, hãy tải lại trước khi duyệt"
                )

            if decision.action == "revise":
                if decision.insight_review is None:
                    await self._revise_report(record, plan, draft, decision.feedback or "")
                else:
                    await self._review_insights(record, plan, draft, decision, viewer)
                self.store.save(record)
                _log_decision("gate2", record, decision.action, viewer)
                return record
            if decision.action == "reject":
                self._reject(record, plan, decision.feedback)
                self.store.save(record)
                await _forget_reading(record)
                _log_decision("gate2", record, decision.action, viewer)
                return record

            summary = decision.edited_summary or draft.summary_text
            if summary is None:
                raise InvalidTicketRequestError("Báo cáo chưa có lời tóm tắt; hãy nhập edited_summary trước khi publish")
            if decision.edited_summary:
                grounding = _ground_edited_summary(decision.edited_summary, draft, plan)
                if not grounding.passed:
                    raise InvalidTicketRequestError(grounding.detail or "Lời tóm tắt đã sửa không khớp số liệu báo cáo")
            self._check_insight_gate(draft)
            now = self._now()
            evidence = draft.evidence
            record.published_report = PublishedReport(
                report_id=draft.report_id,
                summary_text=summary,
                rows=evidence.rows,
                comparisons=evidence.comparisons,
                thresholds=evidence.thresholds,
                metric_table=evidence.metric_table,
                trend_table=evidence.trend_table,
                chart_choice=draft.chart_choice,
                sources=self._report_builder.sources(plan),
                approved_by=viewer.user_id,
                published_at=now,
                business_insights=self._publish_insights(draft),
            )
            record.ticket = _with(record.ticket, status="published", updated_at=now)
            self.store.save(record)
            logger.info("ticket published id=%s report=%s by=%s", ticket_id, draft.report_id, viewer.user_id)
            _log_decision("gate2", record, decision.action, viewer)
            return record

    # ----- nội bộ -----

    def _authorized_plan(self, record: TicketRecord, viewer: Viewer) -> QueryPlan:
        if record.plan is None:
            raise TicketConflictError(f"Ticket đang ở {record.ticket.status}, chưa có kế hoạch truy vấn")
        denied = _denied_domains(viewer, record.plan)
        if denied:
            # Audit log (contract mục 1 #15); ticket KHÔNG đổi trạng thái, ở lại hàng đợi.
            logger.warning(
                "rbac forbidden ticket=%s user=%s denied=%s", record.ticket.ticket_id, viewer.user_id, denied
            )
            raise ForbiddenDomainsError(denied)
        return record.plan

    @staticmethod
    def _check_revision(sent: int, current: int) -> None:
        if sent != current:
            raise TicketConflictError(f"Kế hoạch đã đổi sang revision {current}, hãy tải lại trước khi duyệt")

    @staticmethod
    def _check_variants(plan: QueryPlan, confirmed: Sequence[str] | None) -> None:
        # Hash nội dung Gate 1 để sau; tạm chỉ khớp tập query_id biến thể.
        variants = {query.query_id for query in plan.queries if query.kind == QueryKind.VARIANT}
        if set(confirmed or []) != variants:
            raise InvalidTicketRequestError(
                f"Phải xác nhận đúng từng query biến thể: {sorted(variants)}" if variants
                else "Kế hoạch không có query biến thể để xác nhận"
            )

    async def _revise(
        self, record: TicketRecord, plan: QueryPlan, feedback: str, *, with_examples: bool = False
    ) -> None:
        """Gate 1 revise: plan `revision + 1` thay plan cũ, hoặc raise mà không đổi gì trên record.

        Feedback mơ hồ / ngoài phạm vi không được làm mất plan đang có → chỉ ghi record khi
        Planner trả `ready` / `too_broad`.

        Args:
            record: Ticket đang revise.
            plan: Plan hiện tại.
            feedback: Góp ý của Analyst.
            with_examples: Thêm mẫu feedback vào `suggestions` của lỗi (chỉ Gate 1; Gate 2
                `requires_replan` chưa kiểm mẫu trên live).

        Raises:
            PlanRevisionError: Planner trả `needs_clarification` / `unsupported`.
        """
        ticket = _asked(record)
        built = await self._planner.revise(ticket, plan, feedback, revision=plan.revision + 1)
        if built.status in (PlannerStatus.NEEDS_CLARIFICATION, PlannerStatus.UNSUPPORTED):
            if built.error is None:
                raise ValueError(f"Planner status={built.status} phải có error")
            logger.info(
                "plan revise refused id=%s revision=%s code=%s", record.ticket.ticket_id, plan.revision, built.error.code
            )
            error = _without_proposal(built.error)  # Analyst không có [Đúng]; plan đề xuất không được lưu
            if with_examples:
                error = error.model_copy(update={"suggestions": _plan_revise_suggestions(plan, error.suggestions)})
            raise PlanRevisionError(error)

        self._apply_plan(record, built, self._now())  # ready / too_broad → awaiting_plan_approval
        record.plan_history.append(plan.model_copy(update={"status": QueryPlanStatus.SUPERSEDED}))
        record.domain_results = []  # revise từ `failed`: kết quả chạy cũ thuộc plan cũ
        record.draft_report = None
        await _forget_reading(record)
        logger.info(
            "plan revised id=%s revision=%s->%s status=%s",
            record.ticket.ticket_id, plan.revision, record.plan.revision, record.plan.status,
        )

    async def _revise_report(self, record: TicketRecord, plan: QueryPlan, draft: DraftReport, feedback: str) -> None:
        """Gate 2 revise: draft `revision + 1` (cùng evidence), hoặc chuyển sang revise plan khi cần đổi dữ liệu.

        Raises:
            ReportRevisionError: Feedback mơ hồ; draft cũ giữ nguyên.
            PlanRevisionError: Feedback đòi đổi dữ liệu nhưng Planner không dựng được plan mới.
            TicketConflictError: Draft hiện tại không tạo lại được (evidence không đủ điều kiện).
        """
        operation = metric_operation(plan)
        locked = operation is not None and operation.op in LOCKED_SUMMARY_OPS
        try:
            result = await self._report_reviser.regenerate(
                draft, feedback, revision=draft.revision + 1, current_revision=draft.revision, plan=plan
            )
        except InvalidEvidenceError as exc:
            logger.warning("report regenerate refused ticket=%s reason=%s", record.ticket.ticket_id, exc)
            if locked:
                message = "Báo cáo này không tạo lại được và lời tóm tắt cố định theo số liệu; hãy từ chối báo cáo"
            else:
                message = "Báo cáo này không tạo lại được; hãy sửa lời qua edited_summary hoặc từ chối báo cáo"
            raise TicketConflictError(message) from None

        if result.status == "requires_replan":
            # Đang ở awaiting_report_review nên không bắt Analyst sang Gate 1 (sẽ 409): revise plan luôn.
            logger.info("report revise requires replan id=%s", record.ticket.ticket_id)
            await self._revise(record, plan, feedback)
            return
        if locked:
            # Bộ viết lại chỉ biết báo cáo UC03: với loại này nó thay lời đúng bằng "chưa có dòng chiến dịch" (2026-12-24).
            raise ReportRevisionError(
                Error(code="needs_clarification", message=LOCKED_SUMMARY_MESSAGE, suggestions=revise_examples(plan))
            )
        if result.status == "needs_clarification" or result.draft is None:
            message = result.message or "Nêu rõ cách trình bày hoặc nội dung diễn giải cần chỉnh."
            raise ReportRevisionError(
                Error(code="needs_clarification", message=message, suggestions=REPORT_REVISE_SUGGESTIONS)
            )

        revision = result.revision if result.revision is not None else draft.revision + 1
        # Presentation-only revise keeps the chart the Analyst already saw; changing charts via feedback is future work.
        same_evidence = result.draft.evidence == draft.evidence
        choice = draft.chart_choice if same_evidence else None
        revised = result.draft.model_copy(update={"revision": revision, "chart_choice": choice})
        if draft.business_insights is not None and same_evidence:
            # Insight giữ nguyên nội dung nhưng gắn sang revision mới → DA phải xác minh lại.
            revised.business_insights = self._rebind(draft.business_insights, revised, plan)
        record.draft_report = revised
        record.ticket = _with(record.ticket, updated_at=self._now())
        logger.info(
            "report revised id=%s report=%s revision=%s->%s",
            record.ticket.ticket_id, record.draft_report.report_id, draft.revision, revision,
        )

    def _reject(self, record: TicketRecord, plan: QueryPlan, feedback: str | None) -> None:
        now = self._now()
        record.plan = plan.model_copy(update={"status": QueryPlanStatus.REJECTED})
        record.error = None
        record.ticket = _with(record.ticket, status="rejected", feedback=feedback, updated_at=now)
        logger.info("ticket rejected id=%s", record.ticket.ticket_id)

    def _apply_plan(self, record: TicketRecord, built: PlanBuildResult, now: datetime) -> None:
        """Map kết quả Planner → `Ticket.status` (contract mục 3).

        `needs_clarification` có `error.proposal`: plan của ứng viên vào `pending_*` (không
        phải `plan`, chưa qua Gate 1). Mọi kết quả khác xóa `pending_*`.
        """
        proposing = False
        if built.status == PlannerStatus.NEEDS_CLARIFICATION:
            status: TicketStatus = "needs_clarification"
            proposing = built.error is not None and built.error.proposal is not None and built.plan is not None
        elif built.status == PlannerStatus.UNSUPPORTED:
            status = "unsupported"
        else:  # ready hoặc too_broad: đều có plan chờ Gate 1
            if built.plan is None:
                raise ValueError(f"Planner status={built.status} phải có plan")
            status = "awaiting_plan_approval"
        record.pending_plan = built.plan if proposing else None
        record.pending_bindings = dict(built.bindings) if proposing else {}
        record.plan = None if proposing else built.plan
        record.bindings = {} if proposing else dict(built.bindings)
        record.previous_report = None  # plan mới: số của lần duyệt trước không còn so được
        record.error = built.error
        record.ticket = _with(record.ticket, status=status, updated_at=now)
        MONITOR.record("planner", status)

    def _apply_results(
        self, record: TicketRecord, plan: QueryPlan, results: list[DomainResult], viewer: Viewer
    ) -> None:
        """Gate 1 đã chạy: lỗi nguồn / lệch grain → `failed`, ổn → `awaiting_report_review` + draft."""
        now = self._now()
        draft = None
        error = None
        failed_domains = [result.domain for result in results if result.status != "ok"]
        if failed_domains:
            error = Error(
                code="source_error",
                message=f"Không lấy được dữ liệu {_labels(failed_domains)}. Analyst có thể sửa hoặc từ chối kế hoạch.",
            )
        else:
            reason = None
            try:
                draft = self._report_builder.build(plan, results)
            except InvalidEvidenceError as exc:
                reason = str(exc)
                logger.warning("invalid report evidence ticket=%s reason=%s", record.ticket.ticket_id, exc)
            if draft is None or draft.evidence.checks.grain == "fail":
                # Mã lỗi giữ `grain_error` (contract); chỉ lời nhắn đổi theo lý do của nhánh INT-02.
                error = Error(code="grain_error", message=_METRIC_DATA_ERRORS.get(reason, _GRAIN_ERROR_MESSAGE))
                draft = None

        status: TicketStatus = "awaiting_report_review" if draft is not None else "failed"
        MONITOR.record("report", status)
        if draft is not None:
            inspect_output(draft.summary_text, source="report_summary")  # tầng 6: chỉ log, không chặn
        ticket = _with(record.ticket, status=status, updated_at=now)
        record.plan = plan.model_copy(update={"status": QueryPlanStatus.APPROVED})
        record.domain_results = results
        record.draft_report = draft
        record.error = error
        record.ticket = ticket
        logger.info(
            "gate1 approved id=%s by=%s status=%s error=%s",
            record.ticket.ticket_id, viewer.user_id, status, record.error and record.error.code,
        )
