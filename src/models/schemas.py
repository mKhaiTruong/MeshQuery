"""Pydantic schemas — schema-first anti-hallucination (good practice #4, team 012).

Vì sao tồn tại: output LLM không validate = không biết lúc nào agent bịa.
Mọi output quan trọng (quyết định reasoning, câu trả lời cuối) PHẢI đi qua
một Pydantic schema ở đây; sai schema → exception tường minh, không có
silent fallback.
"""

import re
from datetime import date
from enum import StrEnum
from typing import Any, Literal, Self
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator, model_validator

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
        if (
            len(periods) != (2 if comparing else 1)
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
