"""Pydantic schemas — schema-first anti-hallucination (good practice #4, team 012).

Vì sao tồn tại: output LLM không validate = không biết lúc nào agent bịa.
Mọi output quan trọng (quyết định reasoning, câu trả lời cuối) PHẢI đi qua
một Pydantic schema ở đây; sai schema → exception tường minh, không có
silent fallback.
"""

import math
from typing import Annotated, Any, Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator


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
# API contract MeshQuery (docs/api_contract.md, demo 21/11)
# ---------------------------------------------------------------------------

Domain = Literal["car_sales", "ride_hailing"]
DataSource = Literal["mysql", "postgres"]
Month = Annotated[str, Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", examples=["2026-10"])]
QueryStatus = Literal[
    "awaiting_approval",
    "clarify",
    "unsupported",
    "forbidden",
    "too_broad",
    "done",
    "rejected",
    "source_error",
    "grain_error",
    "raw_only",
]

DOMAIN_SOURCE: dict[str, str] = {"car_sales": "mysql", "ride_hailing": "postgres"}

# Bảng mục 3 của contract: status nào bắt buộc / cấm plan, result, error.
_NEEDS_PLAN = {
    "awaiting_approval",
    "forbidden",
    "too_broad",
    "done",
    "rejected",
    "source_error",
    "grain_error",
    "raw_only",
}
_NEEDS_RESULT = {"done", "grain_error", "raw_only"}
_NO_RESULT = {"awaiting_approval", "clarify", "unsupported", "forbidden", "too_broad", "rejected"}
_NO_ERROR = {"awaiting_approval", "done", "rejected"}


class QueryRequest(BaseModel):
    """Nhận body của `POST /api/v1/query`."""

    message: str = Field(..., min_length=1, max_length=2000, description="Câu hỏi tiếng Việt")
    session_id: str | None = Field(default=None, description="Có → hỏi tiếp cùng hội thoại; không có → server sinh mới")
    domain_filter: Domain | None = Field(default=None, description="null = Tất cả domain")


class DecisionRequest(BaseModel):
    """Nhận body của `POST /api/v1/query/{session_id}/decision`."""

    action: Literal["approve", "edit", "reject"]
    feedback: str | None = Field(default=None, description="Góp ý khi edit / lý do khi reject")


class SubQuery(BaseModel):
    """Mô tả câu con của plan cho 1 domain, bằng lời để user duyệt ở màn 02b.

    `extra="forbid"` chặn `sql` / `est_cost` lọt vào plan: lúc duyệt plan chưa sinh SQL.
    """

    model_config = ConfigDict(extra="forbid")

    domain: Domain
    source: DataSource
    metric: str = Field(..., min_length=1, description="Tên metric trong catalog YAML")
    description: str = Field(..., min_length=1, description="Mô tả câu con bằng lời")

    @model_validator(mode="after")
    def _check_domain_source(self) -> "SubQuery":
        if DOMAIN_SOURCE[self.domain] != self.source:
            raise ValueError(f"domain {self.domain} phải dùng source {DOMAIN_SOURCE[self.domain]}")
        return self


class Plan(BaseModel):
    """Mô tả kế hoạch truy vấn bằng lời mà user duyệt ở HITL (màn 02b)."""

    model_config = ConfigDict(extra="forbid")

    question_id: Literal["Q1", "Q2", "Q3"]
    periods: list[Month] = Field(..., min_length=1)
    join_key: list[str] = Field(default_factory=lambda: ["month", "region_code"])
    summary: str = Field(..., min_length=1, description="Tóm tắt plan, hiện đầu màn 02b")
    sub_queries: list[SubQuery] = Field(..., min_length=1)

    @model_validator(mode="after")
    def _check_unique_domain(self) -> "Plan":
        domains = [sq.domain for sq in self.sub_queries]
        if len(domains) != len(set(domains)):
            raise ValueError("mỗi domain chỉ có 1 sub_query")
        return self


class DomainValue(BaseModel):
    """Chứa giá trị 1 metric của 1 domain trong 1 dòng kết quả."""

    metric: str
    value: float
    currency: str | None = Field(default=None, description="Chỉ có khi metric là tiền")


class Row(BaseModel):
    """Biểu diễn 1 dòng kết quả đã join, grain = 1 tháng × 1 region_code."""

    month: Month
    region_code: str = Field(..., min_length=1)
    values: dict[Domain, DomainValue] = Field(..., description="Key = domain; domain lỗi / bị lọc thì không có key")


class RawTable(BaseModel):
    """Chứa bảng kết quả thô của 1 domain (chưa join), dùng cho grain_error / raw_only."""

    columns: list[str]
    rows: list[list[Any]]

    @model_validator(mode="after")
    def _check_row_width(self) -> "RawTable":
        width = len(self.columns)
        if any(len(r) != width for r in self.rows):
            raise ValueError(f"mọi dòng phải có đúng {width} giá trị như columns")
        return self


class Source(BaseModel):
    """Mô tả thẻ nguồn màn 03, nơi duy nhất SQL xuất hiện trong response."""

    domain: Domain
    table: str = Field(..., examples=["car_sales.orders"])
    metric_definition: str | None = None
    sql: str = Field(..., min_length=1, description="SQL đã qua Validator và chạy thật")


class Delta(BaseModel):
    """Lưu chênh lệch 1 metric giữa 2 tháng (Q3), tính bằng code."""

    region_code: str
    domain: Domain
    metric: str
    from_month: Month
    to_month: Month
    from_value: float
    to_value: float
    diff: float
    currency: str | None = None

    @model_validator(mode="after")
    def _check_diff(self) -> "Delta":
        expected = self.to_value - self.from_value
        if not math.isclose(self.diff, expected, rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError("diff phải bằng to_value - from_value")
        return self


class Result(BaseModel):
    """Gom kết quả sau khi chạy query: bảng đã join, câu trả lời và nguồn."""

    rows: list[Row]
    answer_text: str | None = Field(..., description="null khi raw_only / grain_error")
    sources: list[Source]
    raw_by_domain: dict[Domain, RawTable] | None = None
    deltas: list[Delta] | None = Field(default=None, description="Chỉ có ở Q3")


class Error(BaseModel):
    """Mô tả lỗi nghiệp vụ trả kèm status (HTTP vẫn 200)."""

    code: str = Field(..., description="Trùng status, hoặc write_not_allowed cho guardrail")
    message: str = Field(..., min_length=1, description="Tiếng Việt, hiện thẳng lên UI")
    suggestions: list[str] | None = None
    denied_domains: list[Domain] | None = Field(default=None, description="Chỉ cho forbidden")


class QueryResponse(BaseModel):
    """Đóng gói response chung của `POST /query` và `POST /decision`.

    Validator ép đúng bảng mục 3 của contract: status nào phải có / không được có
    `plan`, `result`, `error`, và hình dạng `result` / `error` riêng của từng status
    (vd `grain_error` phải có `raw_by_domain`, `denied_domains` chỉ cho `forbidden`).
    """

    session_id: str = Field(..., description="= LangGraph thread_id")
    status: QueryStatus
    plan: Plan | None = None
    result: Result | None = None
    error: Error | None = None

    @model_validator(mode="after")
    def _check_status_payload(self) -> "QueryResponse":
        s = self.status
        if s in _NEEDS_PLAN and self.plan is None:
            raise ValueError(f"status={s} phải có plan")
        if s in _NEEDS_RESULT and self.result is None:
            raise ValueError(f"status={s} phải có result")
        if s in _NO_RESULT and self.result is not None:
            raise ValueError(f"status={s} không được có result")
        if s in _NO_ERROR and self.error is not None:
            raise ValueError(f"status={s} không được có error")
        if s not in _NO_ERROR and self.error is None:
            raise ValueError(f"status={s} phải có error")
        if self.error is not None:
            self._check_error(self.error)
        if self.result is not None:
            self._check_result(self.result)
        return self

    def _check_error(self, error: "Error") -> None:
        s = self.status
        allowed_codes = {s, "write_not_allowed"} if s == "unsupported" else {s}
        if error.code not in allowed_codes:
            raise ValueError(f"error.code={error.code} không hợp lệ với status={s}")
        if error.denied_domains is not None and s != "forbidden":
            raise ValueError("denied_domains chỉ dùng cho status=forbidden")

    def _check_result(self, result: "Result") -> None:
        s = self.status
        if s in ("grain_error", "raw_only") and result.answer_text is not None:
            raise ValueError(f"status={s} phải có answer_text = null")
        if s == "grain_error":
            if result.rows:
                raise ValueError("status=grain_error phải có rows = []")
            if not result.raw_by_domain:
                raise ValueError("status=grain_error phải có raw_by_domain")


class CatalogMetric(BaseModel):
    """Mô tả metric khai báo trong catalog YAML."""

    name: str
    definition: str
    currency: str | None = None


class CatalogColumn(BaseModel):
    """Mô tả cột của 1 bảng trong catalog."""

    name: str
    type: str
    description: str | None = None


class CatalogTable(BaseModel):
    """Mô tả bảng của 1 domain trong catalog."""

    name: str
    columns: list[CatalogColumn]


class CatalogDomain(BaseModel):
    """Mô tả data product của 1 domain: nguồn, owner, metric, bảng."""

    domain: Domain
    source: DataSource
    owner: str | None = None
    metrics: list[CatalogMetric]
    tables: list[CatalogTable]


class CatalogResponse(BaseModel):
    """Đóng gói response của `GET /api/v1/catalog` (đọc từ YAML tĩnh)."""

    domains: list[CatalogDomain]
