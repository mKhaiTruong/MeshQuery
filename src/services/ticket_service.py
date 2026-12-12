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
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4

from langchain_core.runnables import Runnable

from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.plan_builder import (
    CLARIFICATION_MESSAGE,
    PlanBuildError,
    PlanBuildResult,
    QueryValidator,
    _period_label,
    build_query_plan,
    render_interpretation,
)
from src.agents.plan_revision import revise_query_plan
from src.agents.planner import (
    PlannerAnalysis,
    PlannerError,
    PlannerTicket,
    analyze_ticket,
    metric_display_name,
    safe_error_detail,
)
from src.agents.query_registry import Domain
from src.agents.template_selector import BindValue, TemplateSelector
from src.models.schemas import (
    BusinessInsight,
    BusinessInsights,
    ClarificationAnswer,
    DomainResult,
    DraftReport,
    Error,
    InsightEdit,
    InsightRegenerate,
    InsightRemove,
    InsightVerification,
    InsightVerify,
    OperationType,
    PlanDecision,
    PlannerStatus,
    Proposal,
    ProposalSlots,
    PublishedInsight,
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
    bind_insights,
    build_payload,
    insight_content_hash,
    insight_verdict,
)
from src.services.chart_selection import ChartSelector
from src.services.executor import (
    DEV_MAX_ROWS_SCANNED,
    Connector,
    DevQueryValidator,
    ForbiddenDomainsError,
    execute_plan,
)
from src.services.filter_report import validate_filter_summary
from src.services.metric_evidence import (
    MetricEvidenceError,
    build_filter_table,
    build_metric_evidence,
    build_rank_table,
    build_trend_table,
    filter_threshold,
)
from src.services.metric_report import validate_metric_summary
from src.services.rank_report import validate_rank_summary
from src.services.reconciled_report_builder import ReconciledReportBuilder
from src.services.reconciliation import ReconciliationEngine
from src.services.report_builder import DOMAIN_LABELS, ReportBuilder
from src.services.report_builder_adapter import ReportBuilderAdapter
from src.services.report_generator import InvalidEvidenceError
from src.services.report_grounding import GroundingResult, validate_final_report_grounding
from src.services.report_regeneration import ReportRegenerationError, ReportRegenerationResult, regenerate_report
from src.services.trend_report import validate_trend_summary
from src.services.verified_claim_catalog import VerifiedClaimCatalog, build_verified_claim_catalog

logger = logging.getLogger("ai20k.tickets")

PLANNER_QUESTION_MAX = 2000  # = PlannerTicket.question max_length
# Số lượt /clarification tối đa mỗi ticket; lượt sau → 409, không gọi Planner (chặn vòng hỏi lại vô hạn — LLM10).
MAX_CLARIFICATIONS = 3
CLARIFICATION_LIMIT_MESSAGE = f"Đã làm rõ {MAX_CLARIFICATIONS} lần, hãy tạo ticket mới với câu hỏi đầy đủ"
NO_PROPOSAL_MESSAGE = "Không có đề xuất để xác nhận"
CONFIRM_PREFIX = "Xác nhận: "  # dòng ghi vào clarifications khi Manager bấm [Đúng] (#120)


# ---------------------------------------------------------------------------
# Lỗi tầng service → route map sang HTTP code
# ---------------------------------------------------------------------------


class TicketServiceError(Exception):
    """Gốc của lỗi service; `message` hiện thẳng lên UI (tiếng Việt)."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class TicketNotFoundError(TicketServiceError):
    """Ticket không tồn tại, hoặc Manager xem ticket người khác (→ 404, không lộ ticket tồn tại)."""


class TicketConflictError(TicketServiceError):
    """Thao tác sai trạng thái ticket hoặc lệch `revision` (→ 409)."""


class InvalidTicketRequestError(TicketServiceError):
    """Body đúng schema nhưng sai so với state, vd câu làm rõ ghép vượt 2000 ký tự (→ 422)."""


class RevisionRefusedError(TicketServiceError):
    """Feedback revise không dùng được (→ 422, body là `error`); ticket giữ nguyên như trước khi revise.

    Args:
        error: Lý do hiện lên UI, `code` là `needs_clarification` (kèm `suggestions`) hoặc `unsupported`.
    """

    def __init__(self, error: Error):
        super().__init__(error.message)
        self.error = error


class PlanRevisionError(RevisionRefusedError):
    """Planner không dựng được plan mới từ feedback (Gate 1, hoặc Gate 2 `requires_replan`)."""


class ReportRevisionError(RevisionRefusedError):
    """Feedback Gate 2 mơ hồ, không biết trình bày lại draft thế nào."""


REPORT_REVISE_SUGGESTIONS = [
    "Viết ngắn gọn hơn",
    "Dùng ngôn ngữ dễ hiểu, ít thuật ngữ",
    "Trình bày dạng bảng",
]

# Mẫu feedback Gate 1 đã chạy được trên live (#76 mục 4); UI bấm chip = điền nguyên văn vào ô góp ý.
PLAN_REVISE_EXAMPLES = [
    "Chỉ lấy TikTok",
    "Loại thêm Facebook",
    "Không loại Facebook nữa",
    "Đổi kỳ sang 2026-09",
]
UC03_REVISE_EXAMPLES = ["low_ratio = 0.8"]

# Lời tóm tắt của các loại plan này phải đúng bản render tất định (`_ground_edited_summary`) → không sửa tay được.
LOCKED_SUMMARY_OPS = frozenset({
    OperationType.QUERY_METRIC,
    OperationType.RANK_METRIC,
    OperationType.FILTER_METRIC,
    OperationType.TREND_ANALYSIS,
})


def _is_uc03(plan: QueryPlan) -> bool:
    return any(operation.op == OperationType.FLAG_ROAS_GAP for operation in plan.operations)


def _plan_revise_suggestions(plan: QueryPlan, planner_suggestions: Sequence[str] | None) -> list[str]:
    """Gộp chip của Planner (giữ trước) với mẫu feedback Gate 1, bỏ trùng.

    Returns:
        Danh sách chip theo thứ tự hiện, vd `["Dùng Reported ROAS.", "Chỉ lấy TikTok", ..., "low_ratio = 0.8"]`
        (mẫu `low_ratio` chỉ khi plan UC03).
    """
    examples = [*PLAN_REVISE_EXAMPLES, *(UC03_REVISE_EXAMPLES if _is_uc03(plan) else [])]
    return list(dict.fromkeys([*(planner_suggestions or []), *examples]))


# ---------------------------------------------------------------------------
# Phụ thuộc inject
# ---------------------------------------------------------------------------


class Viewer(Protocol):
    """Người gọi API: `routes.MockUser` khớp interface này mà service không phải import routes."""

    @property
    def user_id(self) -> str: ...

    @property
    def role(self) -> str: ...

    @property
    def domains(self) -> frozenset[str]: ...


def _knowledge_scope(viewer: Viewer) -> RetrievalScope | None:
    return RetrievalScope.from_permissions(viewer.role, getattr(viewer, "knowledge_domains", frozenset()))


class Planner(Protocol):
    """Chạy Planner + build plan cho 1 ticket (test thay bằng planner giả trả `PlanBuildResult`)."""

    async def plan(
        self, ticket: PlannerTicket, *, revision: int = 1, knowledge_scope: RetrievalScope | None = None,
    ) -> PlanBuildResult:
        """Phân tích câu hỏi rồi build `QueryPlan` (SQL mẫu đã bind) + `bindings`.

        Raises:
            PlannerError: LLM lỗi / trả JSON sai (route → 502).
            PlanBuildError: Ngân hàng SQL / tham số sai (route → 500).
        """
        ...

    async def revise(
        self, ticket: PlannerTicket, current_plan: QueryPlan, feedback: str, *, revision: int
    ) -> PlanBuildResult:
        """Sửa `current_plan` theo feedback của Analyst thành plan `revision` mới.

        Raises:
            PlannerError: LLM lỗi / trả JSON sai (route → 502).
            PlanBuildError: `revision` sai hoặc ngân hàng SQL lỗi (route → 500).
        """
        ...


def _without_proposal(error: Error | None) -> Error | None:
    """Bỏ `proposal` khỏi lỗi hỏi lại; `message` (đang là câu đề xuất) về câu hỏi lại chung."""
    if error is None or error.proposal is None:
        return error
    return error.model_copy(update={"proposal": None, "message": CLARIFICATION_MESSAGE})


def _ground_edited_summary(edited: str, draft: DraftReport, plan: QueryPlan) -> GroundingResult:
    """Kiểm `edited_summary` ở Gate 2 theo loại plan.

    query / rank / filter metric, trend_analysis: lời phải đúng bản render tất định, dựng lại evidence từ
    `domain_results` của draft. Plan khác: `validate_final_report_grounding` như cũ.

    Raises:
        InvalidTicketRequestError: Không dựng lại được evidence từ draft (vd dữ liệu draft hỏng).
    """
    last_op = plan.operations[-1].op if plan.operations else None
    results = draft.evidence.domain_results
    try:
        if last_op == OperationType.QUERY_METRIC:
            return validate_metric_summary(edited, build_metric_evidence(plan, results))
        if last_op == OperationType.RANK_METRIC:
            args = plan.operations[-1].args
            ranked = build_rank_table(plan, results)
            return validate_rank_summary(edited, ranked, limit=args["limit"], direction=args["direction"])
        if last_op == OperationType.FILTER_METRIC:
            operator, threshold = filter_threshold(plan)
            filtered = build_filter_table(plan, results)
            return validate_filter_summary(edited, filtered, operator=operator, threshold=threshold)
        if last_op == OperationType.TREND_ANALYSIS:
            return validate_trend_summary(edited, build_trend_table(plan, results))
    except MetricEvidenceError as exc:
        raise InvalidTicketRequestError(f"Không dựng lại được evidence của chỉ số: {exc}") from exc
    return validate_final_report_grounding(edited, draft, plan=plan)


# Chip khi Planner không đọc được output LLM sau mọi lượt retry (trước đây 502 `invalid_planner_output`).
REPHRASE_SUGGESTION = (
    "Hệ thống chưa xử lý được câu này. Bạn thử diễn đạt lại, ghi rõ chỉ số và kỳ, ví dụ 'Chi phí quảng cáo tháng 10/2026'."
)


# Lỗi Pydantic chỉ về GIÁ TRỊ số (vượt khoảng / sai kiểu số), không phải field lạ hay guard ngữ nghĩa.
_VALUE_ERROR_TYPES = frozenset({
    "less_than", "less_than_equal", "greater_than", "greater_than_equal",
    "float_type", "float_parsing", "int_type", "int_parsing", "finite_number",
})


def _value_errors_only(errors: tuple[str, ...]) -> bool:
    return bool(errors) and all(set(error.split(",")) <= _VALUE_ERROR_TYPES for error in errors)


class LlmPlanner:
    """Planner thật: `analyze_ticket` (B02, LLM classify) → `build_query_plan` (B03).

    Args:
        llm: LLM classify; `None` = provider thật theo config.
        validator: Validator SQL; `None` = `DevQueryValidator` (guard SELECT-only, `est_cost = 0`).
        selector: Ngân hàng SQL; `None` = manifest mặc định.
        max_rows_scanned: Ngưỡng `too_broad` cho mỗi query.
        summary_label: Chuỗi gắn trước `QueryPlan.summary`, vd nhãn MOCK khi dùng stub LLM.
        stub_revise: `True` khi `PLANNER_LLM=stub`: revise bỏ qua LLM, trả lại plan cũ với
            `revision + 1` (stub chỉ biết trả JSON `PlannerAnalysis`, gọi `revise_query_plan` sẽ luôn ra
            422 hỏi lại (output không bám góp ý)).
    """

    def __init__(
        self,
        llm: Runnable | None = None,
        *,
        validator: QueryValidator | None = None,
        selector: TemplateSelector | None = None,
        max_rows_scanned: int = DEV_MAX_ROWS_SCANNED,
        summary_label: str | None = None,
        stub_revise: bool = False,
    ):
        self._llm = llm
        self._validator = validator if validator is not None else DevQueryValidator()
        self._selector = selector
        self._max_rows_scanned = max_rows_scanned
        self._summary_label = summary_label
        self._stub_revise = stub_revise

    async def plan(
        self, ticket: PlannerTicket, *, revision: int = 1, knowledge_scope: RetrievalScope | None = None,
    ) -> PlanBuildResult:
        """Chạy LLM classify rồi build plan với `revision` cho trước.

        Có ứng viên đề xuất (#120) thì kết quả vẫn `needs_clarification` nhưng mang `plan` /
        `bindings` của ứng viên + `error.proposal` (xem `_propose`).
        """
        try:
            run = await analyze_ticket(ticket, llm=self._llm, knowledge_scope=knowledge_scope)
        except PlannerError as exc:
            # AR12 (N34): LLM điền số sai ràng buộc mọi lượt (vd low_ratio = 1.5 > 1) → hỏi lại, không 502 cho câu
            # hợp lệ. Field lạ (vd "sql" — output độc, redteam RT2-SQL), guard ngữ nghĩa, lỗi provider / mạng
            # vẫn raise như cũ (502, không lưu ticket).
            if str(exc) != "invalid_planner_output" or not _value_errors_only(exc.validation_errors):
                raise
            logger.warning(
                "planner_invalid_output_ask_back attempts=%s errors=%s", exc.attempts, ",".join(exc.validation_errors),
            )
            analysis = PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=[REPHRASE_SUGGESTION])
            return self._label(self._build(analysis, revision))
        built = self._build(run.analysis, revision)
        if run.analysis.proposed is not None:
            built = self._propose(built, run.analysis.proposed, revision, knowledge_scope)
        return self._label(built)

    def _build(self, analysis: PlannerAnalysis, revision: int) -> PlanBuildResult:
        return build_query_plan(
            analysis,
            validator=self._validator,
            max_rows_scanned=self._max_rows_scanned,
            revision=revision,
            selector=self._selector,
        )

    def _propose(
        self,
        refused: PlanBuildResult,
        candidate: PlannerAnalysis,
        revision: int,
        knowledge_scope: RetrievalScope | None,
    ) -> PlanBuildResult:
        """Dựng plan cho ứng viên đề xuất; không dựng được thì giữ nguyên câu hỏi lại cũ.

        Args:
            refused: Kết quả `needs_clarification` của phân tích gốc (giữ `suggestions`).
            candidate: Phân tích READY query_metric đã qua verifier.
            revision: Revision của plan nếu Manager xác nhận.
            knowledge_scope: Scope của người hỏi, để lấy nhãn metric trong catalog.

        Returns:
            `refused` nếu builder lỗi / không ra READY / kỳ không có nhãn. Ngược lại vẫn
            `needs_clarification`, kèm `plan` + `bindings` chờ xác nhận và `error.proposal`
            (`message` = `interpretation`).
        """
        try:
            pending = self._build(candidate, revision)
        except PlanBuildError as exc:
            logger.info("planner_proposal_dropped reason=build_error detail=%s", safe_error_detail(exc))
            return refused
        params = pending.plan.params if pending.plan is not None else None
        period = _period_label(params.period_start, params.period_end, params.grain) if params else None
        # Mỗi điều kiện 1 lý do riêng, kiểm theo thứ tự (trước đây chung "build_<status>" → "build_ready" khó hiểu).
        if pending.status != PlannerStatus.READY:
            reason = f"build_{pending.status}"
        elif period is None:
            reason = "period_label"
        elif refused.error is None:
            reason = "no_refusal_error"
        else:
            reason = None
        if reason is not None:
            logger.info("planner_proposal_dropped reason=%s", reason)
            return refused
        slots = ProposalSlots(
            metric=candidate.metrics[0], period=period,
            channels=params.channels, exclude_channels=params.exclude_channels,
        )
        interpretation = render_interpretation(slots, metric_display_name(slots.metric, knowledge_scope))
        error = refused.error.model_copy(update={
            "message": interpretation, "proposal": Proposal(interpretation=interpretation, slots=slots),
        })
        return PlanBuildResult(
            status=PlannerStatus.NEEDS_CLARIFICATION, plan=pending.plan, error=error, bindings=pending.bindings,
        )

    async def revise(
        self, ticket: PlannerTicket, current_plan: QueryPlan, feedback: str, *, revision: int
    ) -> PlanBuildResult:
        """Gọi `revise_query_plan` (B, #29) với cùng LLM / validator / ngân hàng SQL như `plan`.

        Chế độ stub: build lại từ chính ticket (stub LLM cố định → ra đúng plan cũ) với
        `revision` mới, để có `bindings` mới đi kèm; feedback bị bỏ qua.
        """
        if self._stub_revise:
            return await self.plan(ticket, revision=revision)
        built = await revise_query_plan(
            ticket,
            current_plan,
            feedback,
            revision=revision,
            validator=self._validator,
            max_rows_scanned=self._max_rows_scanned,
            selector=self._selector,
            llm=self._llm,
        )
        return self._label(built)

    def _label(self, built: PlanBuildResult) -> PlanBuildResult:
        if self._summary_label and built.plan is not None:
            plan = built.plan.model_copy(update={"summary": self._summary_label + built.plan.summary})
            built = replace(built, plan=plan)
        return built


class ReportReviser(Protocol):
    """Tạo lại draft Gate 2 từ feedback (test thay bằng bản giả trả `ReportRegenerationResult`)."""

    async def regenerate(
        self, draft: DraftReport, feedback: str, *, revision: int, current_revision: int
    ) -> ReportRegenerationResult:
        """Trình bày lại `draft` theo feedback, giữ nguyên evidence.

        Returns:
            `ready` (kèm draft mới) / `needs_clarification` / `requires_replan` (feedback đòi đổi dữ liệu).

        Raises:
            ReportRegenerationError: LLM lỗi / trả JSON sai (route → 502).
            InvalidEvidenceError: Draft không đủ điều kiện tạo lại (vd Number check fail).
        """
        ...


class LlmReportReviser:
    """Reviser thật: `regenerate_report` (B, #29).

    Args:
        llm: LLM phân loại feedback; `None` = provider thật theo config.
        stub: `True` khi `PLANNER_LLM=stub`: bỏ qua LLM + feedback, trả lại draft cũ với `revision` mới.
    """

    def __init__(self, llm: Runnable | None = None, *, stub: bool = False):
        self._llm = llm
        self._stub = stub

    async def regenerate(
        self, draft: DraftReport, feedback: str, *, revision: int, current_revision: int
    ) -> ReportRegenerationResult:
        """Gọi `regenerate_report` trên evidence của chính draft hiện tại."""
        if self._stub:
            return ReportRegenerationResult(status="ready", draft=draft, revision=revision)
        return await regenerate_report(
            draft, draft.evidence, feedback, revision=revision, current_revision=current_revision, llm=self._llm,
        )


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------


@dataclass
class TicketRecord:
    """Toàn bộ state server của 1 ticket; `TicketView` chỉ là lát cắt theo quyền xem.

    `bindings` (giá trị bind `:param` theo `query_id`) không bao giờ ra API.
    `draft_report` giữ lại sau Gate 2 để audit, nhưng view chỉ trả khi `awaiting_report_review`.
    `plan_history` giữ các plan cũ (`superseded`) sau mỗi lần revise, chỉ để audit, không ra API.
    `pending_plan` / `pending_bindings`: plan dựng sẵn cho `error.proposal` (#120), chờ Manager
    bấm [Đúng]; không bao giờ ra API, bị xóa ở mọi lần `_apply_plan` không có proposal.
    """

    ticket: Ticket
    error: Error | None = None
    plan: QueryPlan | None = None
    bindings: dict[str, dict[str, BindValue]] = field(default_factory=dict)
    pending_plan: QueryPlan | None = None
    pending_bindings: dict[str, dict[str, BindValue]] = field(default_factory=dict)
    domain_results: list[DomainResult] = field(default_factory=list)
    draft_report: DraftReport | None = None
    published_report: PublishedReport | None = None
    clarifications: list[str] = field(default_factory=list)
    plan_history: list[QueryPlan] = field(default_factory=list)


class TicketRepository(Protocol):
    """Nơi lưu `TicketRecord`; service chỉ đọc/ghi qua 3 method này.

    Pattern: repository. Mọi thao tác đổi state gọi `save(record)` ở cuối (trong lock của ticket)
    → đổi sang store bền (vd Postgres JSONB) chỉ cần 1 implementation mới, không sửa service.
    """

    def get(self, ticket_id: str) -> TicketRecord | None:
        """Trả record theo `ticket_id`, `None` nếu không có."""
        ...

    def list_newest_first(self) -> list[TicketRecord]:
        """Trả mọi record, ticket tạo sau đứng trước."""
        ...

    def save(self, record: TicketRecord) -> None:
        """Ghi record (tạo mới hoặc ghi đè theo `ticket.ticket_id`)."""
        ...


class InMemoryTicketRepository(dict[str, TicketRecord]):
    """Repository trong RAM (restart server là mất), dùng cho demo và test.

    Kế thừa `dict` (`get` có sẵn) để test cũ vẫn đọc / xóa store như dict. Ghi đè key cũ
    giữ nguyên vị trí chèn ban đầu → thứ tự "mới tạo trước" không đổi sau mỗi lần `save`.
    """

    def list_newest_first(self) -> list[TicketRecord]:
        """Trả record theo thứ tự chèn ngược (không theo `created_at`, xem `TicketService.list_tickets`)."""
        return list(reversed(self.values()))

    def save(self, record: TicketRecord) -> None:
        """Ghi record theo `ticket.ticket_id`."""
        self[record.ticket.ticket_id] = record


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _with(ticket: Ticket, **update) -> Ticket:
    # model_copy không chạy validator → dựng lại để vẫn ép luật feedback / updated_at.
    return Ticket.model_validate({**ticket.model_dump(), **update})


def _denied_domains(viewer: Viewer, plan: QueryPlan) -> list[Domain]:
    return [domain for domain in plan.domains if domain not in viewer.domains]


def _labels(domains: Iterable[Domain]) -> str:
    return ", ".join(DOMAIN_LABELS[domain] for domain in domains)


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


class TicketService:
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
            )
        draft = record.draft_report if record.ticket.status == "awaiting_report_review" else None
        return TicketView(
            ticket=record.ticket, plan=record.plan, draft_report=draft, published_report=published, error=record.error,
            clarifications=clarifications,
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

    def list_tickets(self, viewer: Viewer, status: TicketStatus | None = None) -> list[TicketRecord]:
        """Liệt kê ticket mới tạo trước; Manager chỉ thấy ticket mình tạo.

        Sort theo thứ tự chèn, không theo `created_at`: trên Windows 2 ticket tạo sát nhau
        có thể trùng timestamp.
        """
        return [
            record
            for record in self.store.list_newest_first()
            if (viewer.role == "analyst" or record.ticket.created_by == viewer.user_id)
            and (status is None or record.ticket.status == status)
        ]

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

    async def create(self, request: TicketCreate, viewer: Viewer) -> TicketRecord:
        """Tạo ticket và chạy Planner đồng bộ; Planner lỗi thì không lưu gì.

        Returns:
            Record ở `awaiting_plan_approval` (plan có thể `too_broad` + error), `needs_clarification`
            (error có `suggestions`) hoặc `unsupported`.

        Raises:
            PlannerError | PlanBuildError: Lỗi kỹ thuật của Planner, ticket không được lưu.
        """
        built = await self._planner.plan(
            PlannerTicket(question=request.question, grain=request.grain, period_hint=request.period_hint),
            knowledge_scope=_knowledge_scope(viewer),
        )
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
        self._apply_plan(record, built, now)
        self.store.save(record)
        logger.info("ticket created id=%s by=%s status=%s", ticket.ticket_id, viewer.user_id, record.ticket.status)
        return record

    async def clarify(self, ticket_id: str, answer: ClarificationAnswer, viewer: Viewer) -> TicketRecord:
        """Trả lời câu hỏi lại: xác nhận đề xuất, hoặc ghép câu trả lời rồi chạy lại Planner.

        Thứ tự kiểm: sai status → 409, đủ `MAX_CLARIFICATIONS` lượt → 409, rồi mới tới 2 nhánh:

        - `confirm = true` ([Đúng], #120): dựng plan từ `pending_plan` / `pending_bindings` đã lưu,
          **không gọi Planner / LLM** (nên không tính `LLM_DAILY_CAP`) → `awaiting_plan_approval`.
          Vẫn tính 1 lượt: `clarifications` thêm "Xác nhận: <proposal.interpretation>".
        - `choice` ("Chat thêm" hoặc chip): 1 chip trong `error.suggestions` hoặc câu Manager tự gõ
          (độ dài / ký tự ẩn đã chặn ở schema). Ghép câu gốc + các lượt trước + `choice` rồi chạy
          lại Planner; vẫn mơ hồ → `needs_clarification` với lựa chọn mới (proposal cũ bị bỏ).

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
            if answer.confirm:
                self._confirm_proposal(record)
                self.store.save(record)
                return record
            if answer.choice is None:  # schema đã chặn (confirm=false → choice bắt buộc); phòng gọi trực tiếp
                raise InvalidTicketRequestError("Thiếu câu trả lời làm rõ")

            question = "\n".join([record.ticket.question, *record.clarifications, answer.choice])
            if len(question) > PLANNER_QUESTION_MAX:
                raise InvalidTicketRequestError("Câu hỏi sau khi làm rõ quá dài, hãy tạo ticket mới")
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
            if record.draft_report is not None and self._chart_selector is not None:
                record.draft_report.chart_choice = await self._chart_selector.select(
                    record.ticket.question, record.draft_report.evidence,
                )
            if record.draft_report is not None and self._business_insights is not None:
                record.draft_report = await self._with_business_insights(record, record.draft_report)
            self.store.save(record)
            _log_decision("gate1", record, decision.action, viewer)
            return record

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
                từ evidence).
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
                _log_decision("gate2", record, decision.action, viewer)
                return record

            summary = decision.edited_summary or draft.summary_text
            if summary is None:
                raise InvalidTicketRequestError("Báo cáo chưa có lời tóm tắt; hãy nhập edited_summary trước khi publish")
            if decision.edited_summary:
                grounding = _ground_edited_summary(decision.edited_summary, draft, plan)
                if not grounding.passed:
                    raise InvalidTicketRequestError(grounding.detail or "Lời tóm tắt đã sửa không khớp số liệu báo cáo")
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

    # ----- Business Insights (#146) -----

    async def _with_business_insights(self, record: TicketRecord, draft: DraftReport) -> DraftReport:
        """Gắn insight vào draft sau Gate 1; mọi lỗi → draft giữ nguyên (insight là phần tùy chọn)."""
        try:
            plan = record.plan
            insights = await self._business_insights.generate(record.ticket.question, plan, draft.evidence)
            if insights is None:
                return draft
            catalog = build_verified_claim_catalog(plan, draft.evidence)
            bound = bind_insights(insights, report_id=draft.report_id, revision=draft.revision, catalog=catalog)
            return draft.model_copy(update={"business_insights": bound})
        except Exception as exc:  # noqa: BLE001 - không để insight chặn Gate 2
            logger.warning("business insights skipped ticket=%s (%s)", record.ticket.ticket_id, type(exc).__name__)
            return draft

    @staticmethod
    def _insight_catalog(draft: DraftReport, plan: QueryPlan) -> VerifiedClaimCatalog:
        try:
            catalog = build_verified_claim_catalog(plan, draft.evidence)
        except Exception:  # noqa: BLE001 - evidence cũ / lỗi catalog → báo DA, không 500
            raise InvalidTicketRequestError("Bằng chứng Business Insights không còn hợp lệ.") from None
        if draft.business_insights is not None and draft.business_insights.evidence_id != catalog.evidence_id:
            raise InvalidTicketRequestError("Evidence ID của Business Insights không khớp bản nháp.")
        return catalog

    def _rebind(self, insights: BusinessInsights, draft: DraftReport, plan: QueryPlan) -> BusinessInsights | None:
        try:
            catalog = build_verified_claim_catalog(plan, draft.evidence)
        except Exception:  # noqa: BLE001
            return None
        return bind_insights(insights, report_id=draft.report_id, revision=draft.revision, catalog=catalog)

    @staticmethod
    def _check_refs(refs: Sequence[str], catalog: VerifiedClaimCatalog) -> None:
        if not set(refs) <= {claim.claim_id for claim in catalog.claims}:
            raise InvalidTicketRequestError("Claim refs của Business Insight không khớp bằng chứng.")

    def insight_evidence(self, ticket_id: str, viewer: Viewer) -> dict:
        """`GET /tickets/{id}/report/insights/evidence`: claim đã kiểm chứng để DA đối chiếu từng insight."""
        record = self.get(ticket_id, viewer)
        plan = self._authorized_plan(record, viewer)
        draft = record.draft_report
        if record.ticket.status != "awaiting_report_review" or draft is None or draft.business_insights is None:
            raise TicketConflictError("Ticket chưa có Business Insights chờ duyệt.")
        catalog = self._insight_catalog(draft, plan)
        payload = build_payload(record.ticket.question, plan, catalog)
        return {
            "report_revision": draft.revision, "evidence_id": catalog.evidence_id,
            "verified_claims": payload["verified_claims"],
        }

    @staticmethod
    def _publish_insights(draft: DraftReport) -> tuple[PublishedInsight, ...] | None:
        """Chỉ insight DA đã xác minh đúng revision + nội dung hiện tại; còn lại bị bỏ (không chặn approve)."""
        insights = draft.business_insights
        if insights is None:
            return None
        published = []
        for item in insights.insights:
            receipt = item.verification
            if (item.review_status != "verified" or receipt is None or item.verdict == "unsupported"
                    or item.insight_id is None or item.report_revision != draft.revision
                    or item.content_hash != insight_content_hash(item) or receipt.content_hash != item.content_hash
                    or receipt.report_revision != draft.revision or receipt.evidence_id != insights.evidence_id):
                continue
            published.append(PublishedInsight(**item.model_dump(
                include={"insight_id", "text", "next_analysis", "claim_refs", "operands"},
            )))
        return tuple(published) or None

    async def _review_insights(
        self, record: TicketRecord, plan: QueryPlan, draft: DraftReport, decision: ReportDecision, viewer: Viewer,
    ) -> None:
        """Gate 2 `insight_review`: verify giữ revision; edit / remove / regenerate tạo draft `revision + 1`."""
        action = decision.insight_review
        insights = draft.business_insights
        if insights is None:
            raise InvalidTicketRequestError("Bản nháp không có Business Insights.")
        catalog = self._insight_catalog(draft, plan)
        items = list(insights.insights)
        target_id = getattr(action, "insight_id", None)
        target = next((item for item in items if item.insight_id == target_id), None)
        if target_id is not None and target is None:
            raise InvalidTicketRequestError("Business Insight không thuộc bản nháp này.")

        if isinstance(action, InsightVerify):
            if target.report_revision != draft.revision or target.content_hash != insight_content_hash(target):
                raise InvalidTicketRequestError("Business Insight không khớp snapshot của bản nháp.")
            if target.content_hash != action.content_hash or (
                    sorted(action.evidence_refs) != sorted(target.claim_refs)):
                raise InvalidTicketRequestError("Xác minh phải dùng đúng content_hash và claim refs của insight.")
            self._check_refs(target.claim_refs, catalog)
            if target.verdict == "unsupported" or insight_verdict(target, catalog) == "unsupported":
                raise InvalidTicketRequestError("Không thể xác minh insight mâu thuẫn với số liệu; hãy sửa hoặc bỏ.")
            items[items.index(target)] = target.model_copy(update={
                "review_status": "verified",
                "verification": InsightVerification(
                    verified_by=viewer.user_id, verified_at=self._now(),
                    reason=action.reason.strip() if action.reason is not None else None,
                    evidence_id=catalog.evidence_id, evidence_refs=action.evidence_refs,
                    report_revision=draft.revision, content_hash=action.content_hash,
                ),
            })
            record.draft_report = draft.model_copy(update={
                "business_insights": insights.model_copy(update={"insights": tuple(items)}),
            })
        else:
            if isinstance(action, InsightRemove):
                items = [] if target is None else [item for item in items if item is not target]
            elif isinstance(action, InsightEdit):
                self._check_refs(action.claim_refs, catalog)
                content = BusinessInsight(
                    text=action.text, next_analysis=action.next_analysis, claim_refs=action.claim_refs,
                    insight_id=target.insight_id,
                )
                verdict = (target.verdict if insight_content_hash(content) == target.content_hash
                           else insight_verdict(content, catalog))
                items[items.index(target)] = content.model_copy(update={"verdict": verdict})
            elif isinstance(action, InsightRegenerate):
                if self._business_insights is None:
                    raise InvalidTicketRequestError("Business Insights đang tắt, không tạo lại được.")
                regenerated = await self._business_insights.generate(
                    record.ticket.question, plan, draft.evidence,
                    feedback=decision.feedback or "", current_insights=tuple(items),
                )
                if regenerated is None:
                    raise ReportRegenerationError("business_insights_regeneration_unavailable")
                if regenerated.evidence_id != catalog.evidence_id:
                    raise InvalidTicketRequestError("Evidence ID của insight tạo lại không khớp bản nháp.")
                items = list(regenerated.insights)
            next_draft = draft.model_copy(update={"revision": draft.revision + 1})
            updated = bind_insights(
                BusinessInsights(evidence_id=catalog.evidence_id, insights=tuple(items)),
                report_id=next_draft.report_id, revision=next_draft.revision, catalog=catalog,
            )
            record.draft_report = next_draft.model_copy(update={"business_insights": updated})
        record.ticket = _with(record.ticket, updated_at=self._now())
        logger.info(
            "insight review id=%s action=%s revision=%s->%s", record.ticket.ticket_id, action.action,
            draft.revision, record.draft_report.revision,
        )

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
        question = "\n".join([record.ticket.question, *record.clarifications])
        ticket = PlannerTicket(question=question, grain=record.ticket.grain, period_hint=record.ticket.period_hint)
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
        try:
            result = await self._report_reviser.regenerate(
                draft, feedback, revision=draft.revision + 1, current_revision=draft.revision
            )
        except InvalidEvidenceError as exc:
            logger.warning("report regenerate refused ticket=%s reason=%s", record.ticket.ticket_id, exc)
            last_op = plan.operations[-1].op if plan.operations else None
            if last_op in LOCKED_SUMMARY_OPS:
                message = "Báo cáo này không tạo lại được và lời tóm tắt cố định theo số liệu; hãy từ chối báo cáo"
            else:
                message = "Báo cáo này không tạo lại được; hãy sửa lời qua edited_summary hoặc từ chối báo cáo"
            raise TicketConflictError(message) from None

        if result.status == "requires_replan":
            # Đang ở awaiting_report_review nên không bắt Analyst sang Gate 1 (sẽ 409): revise plan luôn.
            logger.info("report revise requires replan id=%s", record.ticket.ticket_id)
            await self._revise(record, plan, feedback)
            return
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
        record.error = built.error
        record.ticket = _with(record.ticket, status=status, updated_at=now)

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
