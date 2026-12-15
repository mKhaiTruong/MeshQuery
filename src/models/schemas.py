"""Pydantic schemas: mọi output quan trọng (kể cả của LLM) đi qua schema ở đây; sai → exception, không fallback im lặng."""

import re
import unicodedata
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any, Literal, NamedTuple, Self
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from src.agents.query_registry import METRIC_REGISTRY, Domain


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=5000, description="Tin nhắn từ user")
    session_id: str = Field(
        default_factory=lambda: uuid4().hex,
        description="Thread ID cho checkpointer (HITL multi-turn). Bỏ trống → mỗi request một thread mới",
    )


class ChatResponse(BaseModel):
    response: str = Field(..., description="Phản hồi từ agent")
    analysis: str = Field(default="", description="Phân tích nội bộ (tool trace tóm tắt)")
    session_id: str = Field(default="", description="Thread ID để gửi lại khi resume / chat tiếp")


class AgentDecision(BaseModel):
    """Output của node `reason` — LLM PHẢI trả đúng schema này.

    model_validator enforce nhất quán nội tại (action=tool thì phải có
    tool_name) — bắt lỗi schema ở chỗ sinh ra, không đợi chạy sai ở runtime.
    """

    thought: str = Field(..., min_length=1, description="Suy luận ngắn của agent ở vòng này")
    action: Literal["tool", "final"]
    tool_name: str | None = Field(default=None, description="Bắt buộc nếu action='tool'")
    tool_args: dict = Field(default_factory=dict, description="Tham số cho tool")
    enough_data: bool = Field(
        default=False,
        description="Self-assessment: đã đủ dữ kiện để trả lời chưa?",
    )
    final_answer: str | None = Field(default=None, description="Bắt buộc nếu action='final'")

    @model_validator(mode="after")
    def _check_consistency(self) -> "AgentDecision":
        if self.action == "tool" and not self.tool_name:
            raise ValueError("action='tool' đòi hỏi tool_name không rỗng")
        if self.action == "final":
            if self.tool_name:
                raise ValueError("action='final' không được kèm tool_name")
            if not self.final_answer or not self.final_answer.strip():
                raise ValueError("action='final' đòi hỏi final_answer không rỗng")
        return self


class FinalAnswer(BaseModel):
    """Output của node `finalize` / `finalize_with_partial`."""

    answer: str = Field(..., min_length=1)
    confidence: float = Field(..., ge=0.0, le=1.0)
    used_tools: list[str] = Field(default_factory=list)


class AgentAnswer(BaseModel):
    """Output có cấu trúc của agent (pattern retrieve→synthesize→validate — src/agents/nodes/).

    - `verdict` là Literal → LLM không thể bịa giá trị ngoài tập cho phép.
    - `confidence` bị kẹp trong [0, 1] → không có confidence 1.5 hay -0.3.
    - `citation_ids` ràng buộc: nếu verdict khác "uncertain" thì PHẢI có citation
      (check ở nodes/validate_node.py).
    """

    verdict: Literal["supported", "partially_supported", "unsupported", "uncertain"] = Field(
        description="Mức độ chắc chắn của câu trả lời so với ngữ cảnh"
    )
    confidence: float = Field(ge=0.0, le=1.0, description="Độ tin cậy, kẹp trong [0, 1]")
    answer: str = Field(min_length=1, max_length=2000, description="Câu trả lời cho user")
    citation_ids: list[str] = Field(default_factory=list, description="ID các chunk đã dùng, dạng ['chunk_1', ...]")

    # Quy tắc conservative: khoanh vùng "uncertain" thay vì bịa "supported" (inspire team 012).
    def is_safe(self) -> bool:
        if self.verdict != "uncertain" and not self.citation_ids:
            return False
        if self.verdict == "supported" and self.confidence < 0.6:
            return False
        return True


# ---------------------------------------------------------------------------
# API contract MeshQuery — Ticket flow (docs/api_contract.md mục 3–5, MVP1)
# ---------------------------------------------------------------------------

Grain = Literal["week", "month"]
Priority = Literal["normal", "high"]
TicketStatus = Literal[
    "needs_clarification",
    "unsupported",
    "awaiting_plan_approval",
    "awaiting_report_review",
    "published",
    "rejected",
    "failed",
]
ErrorCode = Literal[
    "needs_clarification",
    "unsupported",
    "write_not_allowed",
    "forbidden",
    "too_broad",
    "source_error",
    "grain_error",
]

# Format `period` theo grain (mục 1 #14): month → YYYY-MM, week → ISO week YYYY-Www.
PERIOD_PATTERN: dict[str, re.Pattern[str]] = {
    "month": re.compile(r"^\d{4}-(0[1-9]|1[0-2])$"),
    "week": re.compile(r"^\d{4}-W(0[1-9]|[1-4]\d|5[0-3])$"),
}

PERIOD_FORMAT: dict[str, str] = {"month": "YYYY-MM", "week": "YYYY-Www"}


class _ErrorRule(NamedTuple):
    """Quy tắc Error của 1 Ticket.status: có bắt buộc không, và error.code nào hợp lệ."""

    required: bool
    codes: frozenset[str]  # rỗng = status này không được kèm Error


# Bảng mục 3, đủ 7 Ticket.status. Không có `forbidden`: RBAC trả body Error
# của HTTP 403, không qua TicketView (mục 1 #15).
_STATUS_ERROR_RULES: dict[str, _ErrorRule] = {
    "needs_clarification": _ErrorRule(True, frozenset({"needs_clarification"})),
    "unsupported": _ErrorRule(True, frozenset({"unsupported", "write_not_allowed"})),
    "failed": _ErrorRule(True, frozenset({"source_error", "grain_error"})),
    "awaiting_plan_approval": _ErrorRule(False, frozenset({"too_broad"})),
    "awaiting_report_review": _ErrorRule(False, frozenset()),
    "published": _ErrorRule(False, frozenset()),
    "rejected": _ErrorRule(False, frozenset()),
}


# Ký tự được phép dù thuộc nhóm control (Cc): xuống dòng / tab trong text người gõ.
_ALLOWED_CONTROL_CHARS = frozenset("\t\n\r")


def normalize_nfc(value: object) -> object:
    """Đưa text người dùng về Unicode NFC trước mọi kiểm tra khác (dùng với `mode="before"`).

    Tiếng Việt gõ kiểu tổ hợp (NFD: "a" + dấu rời) nhìn giống hệt NFC nhưng regex đọc kỳ /
    kênh không khớp; chuẩn hóa ngay ở biên API để Planner, Revise và DB đều thấy NFC.
    Chạy trước `max_length` nên độ dài đo trên bản NFC (ngắn hơn hoặc bằng NFD).

    Args:
        value: Giá trị thô từ body; không phải `str` thì trả nguyên để Pydantic báo lỗi kiểu.

    Returns:
        Chuỗi NFC, hoặc chính `value` nếu không phải chuỗi.
    """
    return unicodedata.normalize("NFC", value) if isinstance(value, str) else value


def reject_hidden_chars(value: str | None) -> str | None:
    """Chặn ký tự ẩn / điều khiển trong text người dùng trước khi vào prompt LLM (LLM01).

    Zero-width (U+200B…), bidi override (U+202E…), tag char (U+E00xx) và control char cho phép
    giấu chỉ thị khỏi mắt người duyệt nhưng LLM vẫn đọc được. Whitelist theo Unicode category:
    loại mọi ký tự nhóm `Cf` (format) và `Cc` (control) trừ tab / xuống dòng.
    Fail-closed: báo lỗi (→ 422), không tự xóa im lặng.

    Args:
        value: Text người dùng gửi; None thì bỏ qua.

    Returns:
        Chính `value`, không đổi.

    Raises:
        ValueError: Có ký tự bị cấm; message nêu mã Unicode đầu tiên gặp, vd `U+200B`.
    """
    if value is None:
        return None
    for char in value:
        if char not in _ALLOWED_CONTROL_CHARS and unicodedata.category(char) in ("Cc", "Cf"):
            raise ValueError(f"Văn bản chứa ký tự ẩn / điều khiển không được phép (U+{ord(char):04X})")
    return value


class TicketCreate(BaseModel):
    """Nhận body của `POST /api/v1/tickets` do Manager gửi.

    `extra="forbid"` → field lạ (vd `sql`, `domain`) bị trả `422`, không lặng lẽ bỏ qua.
    """

    model_config = ConfigDict(extra="forbid")

    # pattern=\S: chặn câu toàn khoảng trắng, khớp PlannerTicket.question (src/agents/planner.py).
    question: str = Field(
        ..., min_length=1, max_length=2000, pattern=r"\S", description="Câu hỏi tiếng Việt của Manager"
    )
    grain: Grain = Field(default="month", description="Mặc định month (mục 1 #14)")
    period_hint: str | None = Field(
        default=None,
        description="Gợi ý kỳ, format theo grain: '2026-10' hoặc '2026-W43'",
        examples=["2026-10"],
    )
    priority: Priority = Field(default="normal", description="Chỉ để sắp hàng đợi Analyst")

    @model_validator(mode="after")
    def _check_period_hint(self) -> "TicketCreate":
        _validate_period_hint(self.period_hint, self.grain)
        return self

    _to_nfc = field_validator("question", mode="before")(normalize_nfc)
    _check_hidden_chars = field_validator("question")(reject_hidden_chars)


def _validate_period_hint(hint: str | None, grain: str) -> None:
    """Kiểm tra `period_hint` đúng format của `grain` (mục 1 #14); `None` thì bỏ qua.

    Raises:
        ValueError: Sai format, hoặc năm không có tuần ISO đó.
    """
    if hint is None:
        return
    # fullmatch thay vì match: `$` của re vẫn khớp trước "\n" cuối chuỗi → "2026-10\n" lọt.
    if not PERIOD_PATTERN[grain].fullmatch(hint):
        raise ValueError(f"period_hint={hint!r} phải có dạng {PERIOD_FORMAT[grain]} khi grain={grain}")
    if grain == "week":
        # Regex cho W53 mọi năm; chỉ năm có 53 tuần ISO mới hợp lệ (vd 2026-W53 có, 2025-W53 không).
        year, week = map(int, hint.split("-W"))
        try:
            date.fromisocalendar(year, week, 1)
        except ValueError as exc:
            raise ValueError(f"period_hint={hint!r}: năm {year} không có tuần ISO {week}") from exc


class Ticket(BaseModel):
    """Mô tả vòng đời 1 ticket; Manager thấy được toàn bộ field này.

    `priority`, `grain`, `period_hint` copy từ `TicketCreate` để Planner chạy lại được
    (`/clarification`, `revise`) mà không cần client gửi lại.
    """

    ticket_id: str = Field(..., min_length=1, description="uuid, = LangGraph thread_id")
    created_by: str = Field(..., min_length=1, description="Lấy từ header X-User")
    question: str = Field(..., min_length=1)
    status: TicketStatus
    priority: Priority = Field(default="normal", description="Chỉ để sắp hàng đợi Analyst")
    grain: Grain = Field(default="month", description="Mặc định month (mục 1 #14)")
    period_hint: str | None = Field(default=None, description="Format theo grain: '2026-10' hoặc '2026-W43'")
    assigned_analyst: str | None = Field(default=None, description="null = ai trong hàng đợi cũng nhận được")
    feedback: str | None = Field(default=None, description="Lý do Analyst reject, chỉ có khi status=rejected")
    # AwareDatetime: bắt buộc có timezone → không lẫn giờ local với UTC khi so sánh / serialize.
    created_at: AwareDatetime
    updated_at: AwareDatetime

    @model_validator(mode="after")
    def _check_feedback_and_time(self) -> "Ticket":
        if self.feedback is not None and self.status != "rejected":
            raise ValueError("feedback chỉ có khi status=rejected")
        if self.updated_at < self.created_at:
            raise ValueError("updated_at không được trước created_at")
        _validate_period_hint(self.period_hint, self.grain)
        return self


class ProposalSlots(BaseModel):
    """Giữ các slot LLM đã điền đủ cho 1 cách hiểu đề xuất (contract mục 5 › Proposal).

    Cùng nghĩa với field cùng tên ở `QueryPlan` / `PlanParams`: `channels = None` là mọi kênh,
    `exclude_channels = None` là không loại kênh nào.
    """

    model_config = ConfigDict(extra="forbid")

    metric: str = Field(..., min_length=1, examples=["reconciled_roas"])
    period: str = Field(..., min_length=1, description="Nhãn kỳ của `_period_label`", examples=["2026-10", "Q3/2026"])
    channels: list[str] | None = None
    exclude_channels: list[str] | None = None


class Proposal(BaseModel):
    """Đề xuất 1 cách hiểu cho Manager bấm [Đúng] (contract mục 1 #19).

    `interpretation` do code sinh từ `slots` theo template (`render_interpretation`), không lấy
    lời LLM, nên câu Manager đọc luôn khớp plan sẽ dựng khi `confirm = true`.
    """

    model_config = ConfigDict(extra="forbid")

    interpretation: str = Field(..., min_length=1)
    slots: ProposalSlots


class Error(BaseModel):
    """Mô tả lỗi nghiệp vụ hiện thẳng lên UI (kèm HTTP 200, riêng forbidden là body của 403)."""

    code: ErrorCode
    message: str = Field(..., min_length=1, description="Tiếng Việt, hiện thẳng lên UI")
    suggestions: list[str] | None = Field(default=None, description="Chip lựa chọn (needs_clarification, too_broad)")
    denied_domains: list[Domain] | None = Field(default=None, description="Chỉ cho forbidden")
    proposal: Proposal | None = Field(default=None, description="Chỉ cho needs_clarification khi đủ slot")

    @model_validator(mode="after")
    def _check_code_fields(self) -> "Error":
        if self.denied_domains is not None and self.code != "forbidden":
            raise ValueError("denied_domains chỉ dùng cho code=forbidden")
        if self.proposal is not None and self.code != "needs_clarification":
            raise ValueError("proposal chỉ dùng cho code=needs_clarification")
        if self.code == "forbidden" and not self.denied_domains:
            raise ValueError("code=forbidden phải có denied_domains")
        if self.code == "needs_clarification" and not self.suggestions:
            raise ValueError("code=needs_clarification phải có suggestions cho Manager chọn")
        return self


class InsightGate(BaseModel):
    """Gate 2: đếm insight; `blocking` > 0 → approve bị 422 (phải verify hoặc remove trước)."""
    total: int = Field(ge=0)
    publishable: int = Field(ge=0)
    blocking: int = Field(ge=0)


class TicketView(BaseModel):
    """Response chung của `/tickets*` và 2 decision (contract mục 5). Validator ép `error` khớp status (mục 3),
    report chỉ đi với đúng status; `plan` / `draft_report` có thể `null` theo quyền xem (mục 5 › Quyền xem)."""

    ticket: Ticket
    # Forward ref: QueryPlan / DraftReport / PublishedReport khai báo phía dưới, rebuild ở cuối file.
    plan: "QueryPlan | None" = Field(default=None, description="Chỉ analyst đủ quyền domain")
    draft_report: "DraftReport | None" = Field(default=None, description="Chỉ analyst, khi awaiting_report_review")
    published_report: "PublishedReport | None" = Field(default=None, description="Khi published")
    error: Error | None = None
    clarifications: list[str] = Field(
        default_factory=list, description="Câu Manager đã trả lời ở /clarification, theo thứ tự (mọi role)"
    )
    insight_gate: InsightGate | None = Field(default=None, description="Chỉ khi draft_report có business_insights")

    @model_validator(mode="after")
    def _check_reports(self) -> "TicketView":
        status = self.ticket.status
        if self.draft_report is not None and status != "awaiting_report_review":
            raise ValueError(f"draft_report chỉ có khi awaiting_report_review, không phải {status}")
        if self.published_report is not None and status != "published":
            raise ValueError(f"published_report chỉ có khi published, không phải {status}")
        if (
            self.plan is not None
            and self.draft_report is not None
            and self.draft_report.evidence.plan_revision != self.plan.revision
        ):
            raise ValueError("draft_report.evidence.plan_revision phải = plan.revision")
        return self

    @model_validator(mode="after")
    def _check_status_error(self) -> "TicketView":
        status = self.ticket.status
        rule = _STATUS_ERROR_RULES[status]

        if self.error is None:
            if rule.required:
                raise ValueError(f"status={status} phải có error")
            return self

        if not rule.codes:
            raise ValueError(f"status={status} không được có error")
        if self.error.code not in rule.codes:
            raise ValueError(f"error.code={self.error.code} không hợp lệ với status={status}")
        return self


class QueryPlanStatus(StrEnum):
    AWAITING_APPROVAL = "awaiting_approval"
    AWAITING_VARIANT_APPROVAL = "awaiting_variant_approval"
    TOO_BROAD = "too_broad"
    APPROVED = "approved"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class OperationType(StrEnum):
    AGGREGATE = "aggregate"
    JOIN = "join"
    RATIO = "ratio"
    FLAG_ROAS_GAP = "flag_roas_gap"
    COMPARE_PERIOD = "compare_period"
    QUERY_METRIC = "query_metric"
    RANK_METRIC = "rank_metric"
    FILTER_METRIC = "filter_metric"
    TREND_ANALYSIS = "trend_analysis"


class Operation(BaseModel):
    op: OperationType
    args: dict[str, Any]


class PlanParams(BaseModel):
    grain: Literal["week", "month"] = "month"
    period_start: date
    period_end: date
    compare_start: date | None = None
    compare_end: date | None = None
    channels: list[str] | None = None
    exclude_channels: list[str] | None = None
    attribution: Literal["linear"]
    low_ratio: float | None = Field(default=None, gt=0, le=1)
    currency: str

    @field_validator("period_start", "period_end", "compare_start", "compare_end", mode="before")
    @classmethod
    def _check_date_format(cls, value: Any) -> Any:
        if value is not None and type(value) is not date:
            if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
                raise ValueError("Expected a date in YYYY-MM-DD format")
        return value

    @model_validator(mode="after")
    def _check_ranges(self) -> Self:
        if self.period_start >= self.period_end:
            raise ValueError("period_start must precede period_end")
        if (self.compare_start is None) != (self.compare_end is None):
            raise ValueError("compare_start and compare_end must be provided together")
        if self.compare_start is not None and self.compare_end is not None:
            if self.compare_start >= self.compare_end:
                raise ValueError("compare_start must precede compare_end")
        return self


class QueryKind(StrEnum):
    TEMPLATE = "template"
    VARIANT = "variant"


class QueryCost(BaseModel):
    rows_scanned: int = Field(strict=True, ge=0)


class PreparedQuery(BaseModel):
    query_id: str
    domain: Domain
    period: str = Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2]|W(0[1-9]|[1-4][0-9]|5[0-3]))$")
    source: Literal["postgres"]
    template_id: str
    template_version: int = Field(strict=True)
    kind: QueryKind
    sql: str
    diff_from_template: str | None = None
    variant_reason: str | None = None
    est_cost: QueryCost

    @model_validator(mode="after")
    def _check_variant_metadata(self) -> Self:
        if self.kind == QueryKind.VARIANT:
            if not (self.diff_from_template and self.variant_reason):
                raise ValueError("Variants require diff_from_template and variant_reason")
        elif self.diff_from_template is not None or self.variant_reason is not None:
            raise ValueError("Template queries require null variant metadata")
        return self


class QueryPlan(BaseModel):
    status: QueryPlanStatus
    revision: int = Field(strict=True, ge=1)
    domains: list[Domain] = Field(min_length=1)
    metrics: list[str]
    operations: list[Operation]
    params: PlanParams
    summary: str
    queries: list[PreparedQuery]

    @model_validator(mode="after")
    def _check_metrics(self) -> Self:
        for metric in self.metrics:
            definition = METRIC_REGISTRY.get(metric)
            if definition is None:
                raise ValueError(f"Unknown metric: {metric}")
            missing = definition.domains.difference(self.domains)
            if missing:
                raise ValueError(f"{metric} requires domain(s): {', '.join(sorted(missing))}")
        return self

    @model_validator(mode="after")
    def _check_queries_and_params(self) -> Self:
        operations = {operation.op for operation in self.operations}
        comparing = OperationType.COMPARE_PERIOD in operations
        if comparing != (self.params.compare_start is not None):
            raise ValueError("Comparison dates are required only for compare_period")

        flagging = OperationType.FLAG_ROAS_GAP in operations
        if not flagging and self.params.low_ratio is not None:
            raise ValueError("low_ratio requires flag_roas_gap")
        if flagging and self.params.low_ratio is None:
            self.params = self.params.model_copy(update={"low_ratio": 0.7})

        query_pairs = {(query.domain, query.period) for query in self.queries}
        periods = {period for _, period in query_pairs}
        expected_pairs = {(domain, period) for domain in self.domains for period in periods}
        if comparing:
            period_count_ok = len(periods) == 2
        elif OperationType.TREND_ANALYSIS in operations:
            # Khớp CAPABILITY_REGISTRY[TREND_ANALYSIS]: periods=3, max_periods=12.
            period_count_ok = 3 <= len(periods) <= 12
        elif OperationType.QUERY_METRIC in operations:
            # query_metric cộng dồn ("Q3/2026", "gộp T8 + T9"): mỗi tháng 1 query, tối đa 12 tháng liên tiếp.
            month_span = 1 <= len(periods) <= 12 and (len(periods) == 1 or self.params.grain == "month")
            period_count_ok = month_span
        else:
            period_count_ok = len(periods) == 1
        if (
            not period_count_ok
            or query_pairs != expected_pairs
            or len(query_pairs) != len(self.queries)
        ):
            raise ValueError("Expected one query per domain and period")
        if any(("-W" in period) != (self.params.grain == "week") for period in periods):
            raise ValueError("Query periods must match the plan grain")

        has_variant = any(query.kind == QueryKind.VARIANT for query in self.queries)
        if self.status == QueryPlanStatus.AWAITING_APPROVAL and has_variant:
            raise ValueError("awaiting_approval requires template queries")
        if self.status == QueryPlanStatus.AWAITING_VARIANT_APPROVAL and not has_variant:
            raise ValueError("awaiting_variant_approval requires a variant query")
        return self


class PlannerStatus(StrEnum):
    READY = "ready"
    NEEDS_CLARIFICATION = "needs_clarification"
    UNSUPPORTED = "unsupported"


class PlannerOutcome(BaseModel):
    """Internal B01 result. The API exposes QueryPlan and Ticket separately."""

    status: PlannerStatus
    plan: QueryPlan | None = None
    suggestions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check_outcome(self) -> Self:
        if self.status == PlannerStatus.READY:
            if self.plan is None or self.plan.status not in {
                QueryPlanStatus.AWAITING_APPROVAL,
                QueryPlanStatus.AWAITING_VARIANT_APPROVAL,
            }:
                raise ValueError("ready requires a plan awaiting approval")
        elif self.plan is not None:
            raise ValueError("Only ready outcomes carry a query plan")

        if bool(self.suggestions) != (self.status == PlannerStatus.NEEDS_CLARIFICATION):
            raise ValueError("Suggestions are required only for needs_clarification")
        return self


class DomainResult(BaseModel):
    """Mô tả bảng thô 1 `PreparedQuery` trả về, chưa join (contract mục 5 › DomainResult)."""

    query_id: str = Field(..., min_length=1)
    domain: Domain
    status: Literal["ok", "source_error"]
    columns: list[str]
    rows: list[list[Any]] = Field(description="rows[i][j] ứng với columns[j]")
    elapsed_ms: int = Field(strict=True, ge=0)

    @model_validator(mode="after")
    def _check_shape(self) -> Self:
        if self.status == "source_error" and self.rows:
            raise ValueError("source_error không được có rows")
        if any(len(row) != len(self.columns) for row in self.rows):
            raise ValueError("Mỗi row phải có đúng len(columns) phần tử")
        return self


# ---------------------------------------------------------------------------
# Gate 1 / Gate 2 (docs/api_contract.md mục 4–5): request decision + chuỗi report.
# ---------------------------------------------------------------------------

DecisionAction = Literal["approve", "revise", "reject"]
CheckResult = Literal["pass", "fail"]


class ClarificationAnswer(BaseModel):
    """Nhận body của `POST /tickets/{id}/clarification`.

    `choice` là 1 chip trong `error.suggestions` hoặc câu Manager tự gõ; không bắt buộc thuộc
    danh sách gợi ý. Chặn ở đây: 1–2000 ký tự, có ký tự khác khoảng trắng, không ký tự ẩn / điều khiển.
    `confirm = true` là bấm [Đúng] cho `error.proposal` (contract mục 1 #19): khi đó không gửi
    `choice`; ngược lại `choice` bắt buộc. Sai luật → ValidationError (422 ở route).
    """

    model_config = ConfigDict(extra="forbid")

    # max_length đồng bộ với TicketCreate.question / feedback: chặn body dài vô hạn (LLM10).
    choice: str | None = Field(default=None, min_length=1, max_length=2000, pattern=r"\S", examples=["Tháng 10/2026"])
    confirm: bool = False

    _to_nfc = field_validator("choice", mode="before")(normalize_nfc)
    _check_hidden_chars = field_validator("choice")(reject_hidden_chars)

    @model_validator(mode="after")
    def _check_choice_or_confirm(self) -> Self:
        if self.confirm and self.choice is not None:
            raise ValueError("confirm=true không đi kèm choice")
        if not self.confirm and self.choice is None:
            raise ValueError("choice bắt buộc khi confirm=false")
        return self


class _Decision(BaseModel):
    """Gom field chung của 2 decision: `action`, `revision`, `feedback`."""

    model_config = ConfigDict(extra="forbid")

    action: DecisionAction
    # strict: JSON "1" (string) hay true không được ép thành revision 1.
    revision: int = Field(..., strict=True, ge=1, description="Phải = QueryPlan.revision hiện tại, sai → 409")
    # max_length như TicketCreate.question: feedback vào prompt LLM (revise) → chặn token đầu vào vô hạn (LLM10).
    feedback: str | None = Field(default=None, max_length=2000, description="Bắt buộc khi revise / reject")

    _to_nfc = field_validator("feedback", mode="before")(normalize_nfc)
    _check_hidden_chars = field_validator("feedback")(reject_hidden_chars)

    @model_validator(mode="after")
    def _check_feedback(self) -> Self:
        if self.action in ("revise", "reject") and not (self.feedback and self.feedback.strip()):
            raise ValueError(f"action={self.action} bắt buộc có feedback")
        return self


class PlanDecision(_Decision):
    """Nhận body Gate 1 `POST /tickets/{id}/plan/decision`.

    `confirmed_variants` phải đủ mọi `query_id` có `kind = variant` của plan hiện tại;
    cần plan để so nên service check (thiếu → `422`).
    """

    confirmed_variants: list[str] | None = Field(
        default=None, description="Bắt buộc khi plan awaiting_variant_approval + approve"
    )


# ----- Business Insights (#146): bổ sung tùy chọn của DraftReport, DA duyệt từng insight ở Gate 2 -----

InsightVerdict = Literal["supported", "uncertain", "unsupported"]
_SHA256 = r"^[a-f0-9]{64}$"


def _omit_none(value: object) -> bool:
    # Cờ BUSINESS_INSIGHTS_ENABLED tắt → field vắng hẳn khỏi JSON, response giống hệt trước #146.
    return value is None


class InsightContent(BaseModel):
    """Phần nội dung của 1 insight (LLM sinh hoặc DA sửa); `claim_refs` trỏ claim đã kiểm chứng."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=8000, pattern=r"\S")
    claim_refs: tuple[str, ...] = Field(min_length=1, max_length=32)
    next_analysis: str | None = Field(default=None, min_length=1, max_length=8000, pattern=r"\S")

    @model_validator(mode="after")
    def distinct_references(self) -> Self:
        if any(not ref.strip() for ref in self.claim_refs) or len(set(self.claim_refs)) != len(self.claim_refs):
            raise ValueError("claim_refs must be nonblank and distinct")
        return self


class InsightOperand(BaseModel):
    """Đối tượng / metric / kỳ của 1 claim được insight trích → FE focus biểu đồ."""

    model_config = ConfigDict(extra="forbid")

    claim_ref: str
    subject: str
    metric: str
    periods: tuple[str, ...]


class InsightVerification(BaseModel):
    """Biên nhận DA xác minh; chỉ còn hiệu lực khi khớp `report_revision` + `content_hash` hiện tại."""

    model_config = ConfigDict(extra="forbid")

    verified_by: str = Field(min_length=1)
    verified_at: AwareDatetime
    reason: str | None = Field(default=None, min_length=1, pattern=r"\S")
    evidence_id: str = Field(min_length=1)
    evidence_refs: tuple[str, ...] = Field(min_length=1)
    report_revision: int = Field(ge=1)
    content_hash: str = Field(pattern=_SHA256)


class BusinessInsight(InsightContent):
    insight_id: str | None = None
    report_revision: int | None = Field(default=None, ge=1)
    content_hash: str | None = Field(default=None, pattern=_SHA256)
    verdict: InsightVerdict = "uncertain"
    review_status: Literal["pending", "verified"] = "pending"
    verification: InsightVerification | None = None
    operands: tuple[InsightOperand, ...] = ()


class BusinessInsights(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(min_length=1)
    insights: tuple[BusinessInsight, ...]  # rỗng được: DA đã bỏ hết insight


class PublishedInsight(InsightContent):
    insight_id: str
    operands: tuple[InsightOperand, ...] = ()


class InsightEdit(InsightContent):
    action: Literal["edit"]
    insight_id: str = Field(min_length=1, max_length=80)


class InsightRemove(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["remove"]
    insight_id: str | None = Field(default=None, min_length=1, max_length=80, description="null = bỏ hết insight")


class InsightVerify(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["verify"]
    insight_id: str = Field(min_length=1, max_length=80)
    content_hash: str = Field(pattern=_SHA256)
    reason: str | None = Field(default=None, min_length=1, max_length=2000, pattern=r"\S")
    evidence_refs: tuple[str, ...] = Field(min_length=1, max_length=32)


class InsightRegenerate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Literal["regenerate"]


InsightReviewAction = Annotated[
    InsightEdit | InsightRemove | InsightVerify | InsightRegenerate, Field(discriminator="action")
]


class ReportDecision(_Decision):
    """Nhận body Gate 2 `POST /tickets/{id}/report/decision`.

    `edited_summary` bắt buộc khi approve mà `DraftReport.summary_text = null`
    (cần draft để biết nên service check, thiếu → `422`).
    """

    edited_summary: str | None = Field(
        # 8000 (không phải 2000): không vào LLM, draft UC03 nhiều campaign bị cờ có thể > 2000 ký tự.
        default=None, min_length=1, max_length=8000, pattern=r"\S", description="Sửa lời diễn giải; không sửa được số"
    )
    report_revision: int | None = Field(
        default=None, strict=True, ge=1,
        description="Có gửi mà ≠ DraftReport.revision hiện tại → 409; bắt buộc khi có insight_review",
    )
    insight_review: InsightReviewAction | None = Field(
        default=None, description="Duyệt Business Insight (#146): chỉ đi với action=revise + report_revision",
    )

    _summary_to_nfc = field_validator("edited_summary", mode="before")(normalize_nfc)

    @model_validator(mode="after")
    def _check_feedback(self) -> Self:
        if self.insight_review is None:
            return super()._check_feedback()
        if self.action != "revise" or self.edited_summary is not None or self.report_revision is None:
            raise ValueError("insight_review cần action=revise và report_revision, không kèm edited_summary")
        if isinstance(self.insight_review, InsightRegenerate) and not (self.feedback and self.feedback.strip()):
            raise ValueError("regenerate bắt buộc có feedback")
        return self


class EvidenceRow(BaseModel):
    """Mô tả 1 dòng `period × campaign_id` sau join + ratio (engine của C, bằng code)."""

    period: str
    campaign_id: str
    campaign_name: str
    channel: str
    ad_spend: float
    attributed_revenue: float
    reconciled_revenue: float
    reported_roas: float | None = Field(description="null khi ad_spend = 0")
    reconciled_roas: float | None = Field(description="null khi ad_spend = 0")
    # 3 cờ chỉ có khi plan có flag_roas_gap (mục 1 #18).
    reported_high: bool | None = None
    reconciled_low: bool | None = None
    flagged: bool | None = None
    currency: str


class Comparison(BaseModel):
    """Mô tả chênh 1 metric giữa 2 kỳ của 1 campaign (`compare_period`, tính bằng code)."""

    campaign_id: str
    metric: str
    base_period: str
    target_period: str
    base_value: float | None
    target_value: float | None
    diff: float | None = Field(description="target_value − base_value; null khi thiếu 1 kỳ")


class Threshold(BaseModel):
    """Mô tả ngưỡng đánh cờ của 1 period để Analyst kiểm (mục 1 #18)."""

    reported_roas_median: float
    low_ratio: float = Field(gt=0, le=1)
    campaigns_with_spend: int = Field(ge=0)


class MetricRow(BaseModel):
    """Mô tả giá trị 1 metric của 1 campaign trong `MetricTable`.

    `campaign_name` / `channel` chỉ có khi plan query Marketing; `value` null khi ROAS có spend = 0.
    """

    campaign_id: str = Field(..., min_length=1)
    campaign_name: str | None = None
    channel: str | None = None
    value: Decimal | None = Field(default=None, allow_inf_nan=False)


class MetricTable(BaseModel):
    """Mô tả bảng 1 metric theo campaign của 1 kỳ (query_metric; sau này rank / filter / trend).

    Không dùng `EvidenceRow` vì nó bắt điền đủ cột của cả 2 domain, kể cả domain không được query.
    """

    metric: str = Field(..., min_length=1)
    period: str = Field(..., min_length=1)
    unit: Literal["VND", "ratio"]
    rows: list[MetricRow]


class TrendRow(BaseModel):
    """Mô tả chuỗi giá trị 1 metric của 1 campaign qua các kỳ trong `TrendTable`.

    `values[i]` ứng với `TrendTable.periods[i]`; null khi campaign không có dòng ở kỳ đó
    (hoặc ROAS có spend = 0).
    """

    campaign_id: str = Field(..., min_length=1)
    campaign_name: str | None = None
    channel: str | None = None
    values: list[Decimal | None]


class TrendTable(BaseModel):
    """Mô tả bảng 1 metric theo campaign × kỳ (trend_analysis), kèm dòng tổng mỗi kỳ.

    Mỗi kỳ tính bằng đúng luật của `MetricTable` (join theo period × campaign_id, thiếu Sales → 0).
    """

    metric: str = Field(..., min_length=1)
    unit: Literal["VND", "ratio"]
    periods: list[str] = Field(min_length=1)
    rows: list[TrendRow]
    totals: list[Decimal | None] = Field(description="Tổng mỗi kỳ trên campaign của kỳ đó; ROAS = Σ doanh thu / Σ spend")

    @model_validator(mode="after")
    def _check_shape(self) -> Self:
        width = len(self.periods)
        if len(set(self.periods)) != width:
            raise ValueError("periods phải khác nhau")
        if len(self.totals) != width or any(len(row.values) != width for row in self.rows):
            raise ValueError("Mỗi dòng và totals phải có đúng 1 giá trị cho mỗi kỳ")
        numbers = [*self.totals, *(value for row in self.rows for value in row.values)]
        if any(value is not None and not value.is_finite() for value in numbers):
            raise ValueError("Giá trị trend phải hữu hạn")
        return self


class ReportChecks(BaseModel):
    """Mô tả kết quả check của report: `grain` (join được không) và `number` (lời khớp số)."""

    grain: CheckResult
    number: Literal["pass", "fail", "skipped"]


class EvidenceBundle(BaseModel):
    """Đóng gói bằng chứng của 1 lần chạy plan: bảng thô từng domain + dòng đã join."""

    plan_revision: int = Field(strict=True, ge=1)
    domain_results: list[DomainResult] = Field(min_length=1)
    rows: list[EvidenceRow] = Field(description="[] khi grain_error hoặc chưa có aggregator")
    comparisons: list[Comparison] | None = None
    thresholds: dict[str, Threshold] | None = None
    metric_table: MetricTable | None = Field(default=None, description="Chỉ khi plan query / rank / filter metric")
    trend_table: TrendTable | None = Field(default=None, description="Chỉ khi plan trend_analysis")
    checks: ReportChecks

    @model_validator(mode="after")
    def _check_grain(self) -> Self:
        if self.checks.grain == "fail" and self.rows:
            raise ValueError("checks.grain=fail thì rows phải rỗng")
        return self


ChartKind = Literal[
    "kpi", "hbar", "hbar_grouped", "column", "column_grouped", "diverging_bar", "line", "donut", "histogram", "table",
]
ChartIntent = Literal[
    "single_value", "ranking", "comparison", "change_over_time", "part_to_whole",
    "distribution", "correlation", "deviation", "lookup",
]


class ChartChoice(BaseModel):
    """A validated chart ID, frozen with the draft; never contains query values or LLM-generated titles."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(min_length=1, max_length=120, pattern=r"^[a-z][a-z0-9_]*:[a-z][a-z0-9_]*$")
    kind: ChartKind
    intent: ChartIntent
    source: Literal["llm", "fallback"]

    @model_validator(mode="after")
    def _check_kind(self) -> Self:
        if self.id.rsplit(":", 1)[1] != self.kind:
            raise ValueError("chart ID suffix must match kind")
        return self


class DraftReport(BaseModel):
    """Mô tả report chờ Gate 2; `summary_text = null` thì Analyst tự viết qua `edited_summary`."""

    report_id: str = Field(..., min_length=1)
    revision: int = Field(
        default=1, strict=True, ge=1, description="Revision của draft, tăng mỗi lần revise Gate 2; tách khỏi plan_revision",
    )
    summary_text: str | None = Field(description="Bắt buộc có key; null khi chưa có / không qua Number check")
    evidence: EvidenceBundle
    chart_choice: ChartChoice | None = Field(default=None, description="Optional chart choice; absent in old tickets")
    business_insights: BusinessInsights | None = Field(
        default=None, exclude_if=_omit_none, description="#146; vắng khi cờ tắt hoặc LLM không sinh được",
    )

    @model_validator(mode="after")
    def _check_number(self) -> Self:
        number = self.evidence.checks.number
        if number == "fail" and self.summary_text is not None:
            raise ValueError("checks.number=fail thì summary_text phải null")
        if number == "pass" and self.summary_text is None:
            raise ValueError("checks.number=pass phải có summary_text")
        return self


class SourceRef(BaseModel):
    """Mô tả nguồn số liệu cho Manager: domain, bảng, định nghĩa metric (không có SQL)."""

    domain: Domain
    tables: list[str]
    metric_definition: str = Field(..., min_length=1)
    template_id: str = Field(..., min_length=1)


class PublishedReport(BaseModel):
    """Mô tả report đã qua Gate 2, Manager đọc; số liệu copy từ evidence và đóng băng."""

    report_id: str = Field(..., min_length=1)
    summary_text: str = Field(..., min_length=1, pattern=r"\S")
    rows: list[EvidenceRow]
    comparisons: list[Comparison] | None = None
    thresholds: dict[str, Threshold] | None = None
    metric_table: MetricTable | None = Field(default=None, description="Copy từ evidence; ticket cũ không có")
    trend_table: TrendTable | None = Field(default=None, description="Copy từ evidence; ticket cũ không có")
    chart_choice: ChartChoice | None = Field(default=None, description="Frozen copy of the choice reviewed at Gate 2")
    sources: list[SourceRef] = Field(min_length=1)
    approved_by: str = Field(..., min_length=1)
    published_at: AwareDatetime
    business_insights: tuple[PublishedInsight, ...] | None = Field(
        default=None, exclude_if=_omit_none, description="#146: chỉ insight DA đã xác minh; vắng khi không có",
    )


# TicketView dùng forward ref tới 3 model trên → resolve sau khi đã khai báo đủ.
TicketView.model_rebuild()
