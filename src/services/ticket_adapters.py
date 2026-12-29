"""Ticket service adapters: Planner / report reviser protocols and their LLM implementations (split from ticket_service.py, which re-exports it)."""

import logging
from collections.abc import Sequence
from dataclasses import replace
from typing import Protocol

from langchain_core.runnables import Runnable

from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.own_data import after_planner, before_planner, channel_issue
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
from src.agents.query_registry import DATA_SCOPE
from src.agents.template_selector import TemplateSelector
from src.models.schemas import (
    DraftReport,
    Error,
    OperationType,
    PlannerStatus,
    Proposal,
    ProposalSlots,
    QueryPlan,
)
from src.services.comparison_report import is_comparison_report, validate_comparison_summary
from src.services.executor import (
    DEV_MAX_ROWS_SCANNED,
    DevQueryValidator,
)
from src.services.filter_report import validate_filter_summary
from src.services.metric_evidence import (
    MetricEvidenceError,
    build_filter_table,
    build_metric_evidence,
    build_rank_table,
    build_trend_table,
    filter_threshold,
    metric_operation,
)
from src.services.metric_report import validate_metric_summary
from src.services.rank_report import validate_rank_summary
from src.services.report_grounding import GroundingResult, validate_final_report_grounding
from src.services.report_regeneration import ReportRegenerationResult, regenerate_report
from src.services.revise_examples import revise_examples
from src.services.ticket_errors import InvalidTicketRequestError
from src.services.trend_report import left_out_of, validate_trend_summary

logger = logging.getLogger("ai20k.tickets")


def _plan_revise_suggestions(plan: QueryPlan, planner_suggestions: Sequence[str] | None) -> list[str]:
    """Gộp chip của Planner (giữ trước) với mẫu feedback Gate 1, bỏ trùng.

    Returns:
        Danh sách chip theo thứ tự hiện, vd `["Dùng Reported ROAS.", "Đổi kỳ sang tháng 10/2026", "Chỉ lấy TikTok"]`.
        UI bấm chip = điền nguyên văn vào ô góp ý.
    """
    return list(dict.fromkeys([*(planner_suggestions or []), *revise_examples(plan)]))


# ---------------------------------------------------------------------------
# Phụ thuộc inject
# ---------------------------------------------------------------------------


class Viewer(Protocol):
    """Người gọi API: `auth.AuthUser` khớp interface này mà service không phải import routes."""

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


_OPERATOR_TEXT = {"gt": "trên", "gte": "từ", "lt": "dưới", "lte": "tối đa", "eq": "bằng"}


def _proposal_subject(candidate: PlannerAnalysis, label: str) -> str:
    """Nói đủ thứ sẽ tính trong câu "Ý bạn là: …", không chỉ tên chỉ số.

    Xếp hạng → "chiến dịch nào có chi phí quảng cáo cao nhất" / "3 chiến dịch có …"; lọc → "các chiến dịch có
    chi phí quảng cáo trên 5.000.000đ"; query_metric theo campaign → "chi phí quảng cáo từng chiến dịch".

    Manager bấm Tab là câu này thành câu hỏi mới, nên app phải đọc lại được nó (tests/test_agents/test_proposal_reads_back.py).
    Không viết "top 3 … thấp nhất": "top" nghĩa là cao nhất, app coi 2 chữ đó là trái nhau.
    """
    if ranking := candidate.ranking:
        which = "chiến dịch nào" if ranking.limit == 1 else f"{ranking.limit} chiến dịch"
        return f"{which} có {label} {'thấp' if ranking.direction == 'asc' else 'cao'} nhất"
    if threshold := candidate.threshold:
        money = threshold.unit == "VND"
        value = f"{threshold.value:,.0f}đ".replace(",", ".") if money else str(threshold.value).replace(".", ",")
        return f"các chiến dịch có {label} {_OPERATOR_TEXT[threshold.operator]} {value}"
    return f"{label} từng chiến dịch" if candidate.metric_scope == "campaign" else label


def _without_proposal(error: Error | None) -> Error | None:
    """Bỏ `proposal` khỏi lỗi hỏi lại; `message` (đang là câu đề xuất) về câu hỏi lại chung."""
    if error is None or error.proposal is None:
        return error
    return error.model_copy(update={"proposal": None, "message": CLARIFICATION_MESSAGE})


def _ground_edited_summary(edited: str, draft: DraftReport, plan: QueryPlan) -> GroundingResult:
    """Kiểm `edited_summary` ở Gate 2 theo loại plan.

    query / rank / filter metric, trend_analysis, so sánh 2 kỳ: lời phải đúng bản render tất định, dựng lại evidence từ
    `domain_results` của draft. Plan khác: `validate_final_report_grounding` như cũ.

    Raises:
        InvalidTicketRequestError: Không dựng lại được evidence từ draft (vd dữ liệu draft hỏng).
    """
    operation = metric_operation(plan)
    last_op = operation.op if operation else None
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
            trend = build_trend_table(plan, results)
            return validate_trend_summary(
                edited, trend, add_up=not is_comparison_report(plan), left_out=left_out_of(trend, plan, results),
            )
        if is_comparison_report(plan):
            return validate_comparison_summary(edited, plan, results)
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
        scope = DATA_SCOPE.get()
        if scope is not None:  # the owner asks about their own files (src/agents/own_data.py)
            ticket = before_planner(ticket, scope)
            if isinstance(ticket, PlannerAnalysis):
                return self._label(self._build(ticket, revision))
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
        return self._label(self._answerable(built, revision))

    def _answerable(self, built: PlanBuildResult, revision: int) -> PlanBuildResult:
        scope = DATA_SCOPE.get()
        checked = built if scope is None else after_planner(built, scope)
        return self._build(checked, revision) if isinstance(checked, PlannerAnalysis) else checked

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
        # UC03 đoán năm (HO1 K08) có 2 metric → nhãn "ROAS báo cáo và ROAS đối soát"; slots.metric giữ metric đầu.
        label = _proposal_subject(
            candidate, " và ".join(metric_display_name(metric, knowledge_scope) for metric in candidate.metrics),
        )
        interpretation = render_interpretation(slots, label, candidate.amount)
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
        if (scope := DATA_SCOPE.get()) is not None:
            ticket = before_planner(ticket, scope)
            refused = ticket if isinstance(ticket, PlannerAnalysis) else channel_issue(feedback, scope)
            if refused is not None:
                return self._label(self._build(refused, revision))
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
        return self._label(self._answerable(built, revision))

    def _label(self, built: PlanBuildResult) -> PlanBuildResult:
        if self._summary_label and built.plan is not None:
            plan = built.plan.model_copy(update={"summary": self._summary_label + built.plan.summary})
            built = replace(built, plan=plan)
        return built


class ReportReviser(Protocol):
    """Tạo lại draft Gate 2 từ feedback (test thay bằng bản giả trả `ReportRegenerationResult`)."""

    async def regenerate(
        self, draft: DraftReport, feedback: str, *, revision: int, current_revision: int, plan: QueryPlan | None = None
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
        self, draft: DraftReport, feedback: str, *, revision: int, current_revision: int, plan: QueryPlan | None = None
    ) -> ReportRegenerationResult:
        """Gọi `regenerate_report` trên evidence của chính draft hiện tại."""
        if self._stub:
            return ReportRegenerationResult(status="ready", draft=draft, revision=revision)
        return await regenerate_report(
            draft, draft.evidence, feedback, revision=revision, current_revision=current_revision, plan=plan, llm=self._llm,
        )
