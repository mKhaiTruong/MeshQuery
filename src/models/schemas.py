"""Pydantic schemas — schema-first anti-hallucination (good practice #4, team 012).

Vì sao tồn tại: output LLM không validate = không biết lúc nào agent bịa.
Mọi output quan trọng (quyết định reasoning, câu trả lời cuối) PHẢI đi qua
một Pydantic schema ở đây; sai schema → exception tường minh, không có
silent fallback.
"""

import re
from datetime import date
from typing import Literal, NamedTuple
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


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

Domain = Literal["marketing", "sales"]
Grain = Literal["week", "month"]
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


class TicketCreate(BaseModel):
    """Nhận body của `POST /api/v1/tickets` do Manager gửi.

    `extra="forbid"` → field lạ (vd `sql`, `domain`) bị trả `422`, không lặng lẽ bỏ qua.
    """

    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=1, max_length=2000, description="Câu hỏi tiếng Việt của Manager")
    grain: Grain = Field(default="month", description="Mặc định month (mục 1 #14)")
    period_hint: str | None = Field(
        default=None,
        description="Gợi ý kỳ, format theo grain: '2026-10' hoặc '2026-W43'",
        examples=["2026-10"],
    )
    priority: Literal["normal", "high"] = Field(default="normal", description="Chỉ để sắp hàng đợi Analyst")

    @model_validator(mode="after")
    def _check_period_hint(self) -> "TicketCreate":
        hint = self.period_hint
        if hint is None:
            return self
        # fullmatch thay vì match: `$` của re vẫn khớp trước "\n" cuối chuỗi → "2026-10\n" lọt.
        if not PERIOD_PATTERN[self.grain].fullmatch(hint):
            raise ValueError(
                f"period_hint={hint!r} phải có dạng {PERIOD_FORMAT[self.grain]} khi grain={self.grain}"
            )
        if self.grain == "week":
            # Regex cho W53 mọi năm; chỉ năm có 53 tuần ISO mới hợp lệ (vd 2026-W53 có, 2025-W53 không).
            year, week = map(int, hint.split("-W"))
            try:
                date.fromisocalendar(year, week, 1)
            except ValueError as exc:
                raise ValueError(f"period_hint={hint!r}: năm {year} không có tuần ISO {week}") from exc
        return self


class Ticket(BaseModel):
    """Mô tả vòng đời 1 ticket; Manager thấy được toàn bộ field này."""

    ticket_id: str = Field(..., min_length=1, description="uuid, = LangGraph thread_id")
    created_by: str = Field(..., min_length=1, description="Lấy từ header X-User")
    question: str = Field(..., min_length=1)
    status: TicketStatus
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
        return self


class Error(BaseModel):
    """Mô tả lỗi nghiệp vụ hiện thẳng lên UI (kèm HTTP 200, riêng forbidden là body của 403)."""

    code: ErrorCode
    message: str = Field(..., min_length=1, description="Tiếng Việt, hiện thẳng lên UI")
    suggestions: list[str] | None = Field(default=None, description="Chip lựa chọn (needs_clarification, too_broad)")
    denied_domains: list[Domain] | None = Field(default=None, description="Chỉ cho forbidden")

    @model_validator(mode="after")
    def _check_code_fields(self) -> "Error":
        if self.denied_domains is not None and self.code != "forbidden":
            raise ValueError("denied_domains chỉ dùng cho code=forbidden")
        if self.code == "forbidden" and not self.denied_domains:
            raise ValueError("code=forbidden phải có denied_domains")
        if self.code == "needs_clarification" and not self.suggestions:
            raise ValueError("code=needs_clarification phải có suggestions cho Manager chọn")
        return self


class TicketView(BaseModel):
    """Đóng gói response chung của `/tickets*` và 2 decision.

    MVP1 tạm chỉ có `ticket` + `error`; `plan`, `draft_report`, `published_report`
    thêm sau khi B có `QueryPlan`. Validator ép `error` khớp `ticket.status` (mục 3).
    """

    ticket: Ticket
    error: Error | None = None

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
