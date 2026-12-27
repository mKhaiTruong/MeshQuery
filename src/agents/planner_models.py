"""Planner: planner models (split from planner.py, which re-exports it)."""

from dataclasses import dataclass
from datetime import date
from typing import Literal, Self
from unicodedata import normalize

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

from src.agents.capability_parameters import (
    RankingParameters,
    ThresholdParameters,
)
from src.agents.capability_registry import MetricScope
from src.agents.planner_patterns import Grain
from src.agents.query_registry import (
    Domain,
    PlannerIntent,
)
from src.models.manager_amount import ManagerAmount
from src.models.report_context import AskedRange
from src.models.schemas import PlannerStatus


class PlannerTicket(BaseModel):
    """Fields from TicketCreate used by the Planner."""

    question: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    grain: Grain | None = None
    period_hint: str | None = None

    @field_validator("question", mode="before")
    @classmethod
    def _question_to_nfc(cls, value: object) -> object:
        # Regex đọc kỳ / kênh chạy trên câu gốc: câu NFD ("tháng" gõ dấu rời) không khớp → hỏi lại nhầm.
        return normalize("NFC", value) if isinstance(value, str) else value


class AnalysisFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    grain: Grain | None = Field(
        default=None,
        description="Độ phân giải thời gian (week hoặc month). Dùng null nếu không rõ. "
        "Campaign và total là metric_scope, không phải grain.",
    )
    period_start: date | None = None
    period_end: date | None = None
    compare_start: date | None = None
    compare_end: date | None = None
    channels: list[str] | None = Field(default=None, min_length=1)
    exclude_channels: list[str] | None = None
    low_ratio: float | None = Field(default=None, gt=0, le=1)

    @model_validator(mode="after")
    def check_ranges(self) -> Self:
        for start, end in ((self.period_start, self.period_end), (self.compare_start, self.compare_end)):
            if start is not None and end is not None and start >= end:
                raise ValueError("Period start must precede its exclusive end")
        return self


def _llm_scopes(schema: dict) -> None:
    """Schema dán vào prompt chỉ có 2 lựa chọn cũ: "channel" do code đọc từ câu hỏi (channel_split.py), LLM không chọn."""
    for option in schema.get("anyOf", []):
        if "enum" in option:
            option["enum"] = [scope for scope in option["enum"] if scope != "channel"]


class PlannerAnalysis(BaseModel):
    """Internal B03 input when ready, or a business outcome for the Ticket."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: PlannerStatus
    intent: PlannerIntent | None = None
    domains: list[Domain] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    filters: AnalysisFilters | None = None
    suggestions: list[str] = Field(default_factory=list)
    metric_scope: MetricScope | None = Field(
        default=None,
        description="Phạm vi tổng hợp chỉ cho query_metric: campaign lấy từng chiến dịch, "
        "total lấy một giá trị tổng hợp trong kỳ. Dùng null khi không áp dụng hoặc chưa rõ.",
        exclude_if=lambda value: value is None,
        json_schema_extra=_llm_scopes,
    )
    ranking: RankingParameters | None = Field(default=None, exclude_if=lambda value: value is None)
    threshold: ThresholdParameters | None = Field(default=None, exclude_if=lambda value: value is None)
    trend_periods: list[tuple[date, date]] | None = Field(default=None, exclude_if=lambda value: value is None)
    # PrivateAttr: không lộ ra JSON schema của LLM, LLM không tự điền được.
    # model_copy giữ lại; model_dump / model_validate thì MẤT (không phải field).
    _unsupported_message: str | None = PrivateAttr(default=None)
    # Ứng viên đề xuất (#120): bản READY khi tin phạm vi kênh của LLM. Private → không vào prompt / schema.
    _proposed: "PlannerAnalysis | None" = PrivateAttr(default=None)
    # Số tiền Manager muốn cộng / trừ, code đọc từ câu hỏi (manager_amount.py). Private → LLM không tự thêm được phép tính.
    _amount: ManagerAmount | None = PrivateAttr(default=None)
    # Khoảng Manager hỏi dài hơn trần 1 báo cáo: kỳ trong `filters` là phần gần nhất còn giữ. Code điền, không phải LLM.
    _asked_range: AskedRange | None = PrivateAttr(default=None)

    @classmethod
    def unsupported(cls, message: str) -> Self:
        """Build an unsupported outcome that carries a user-facing reason.

        Args:
            message: Reason shown to the user, e.g. "Chưa có dữ liệu kênh Instagram.".

        Returns:
            An analysis with status unsupported and no suggestions.
        """
        analysis = cls(status=PlannerStatus.UNSUPPORTED)
        analysis._unsupported_message = message
        return analysis

    @property
    def unsupported_message(self) -> str | None:
        """Return the reason set by ``unsupported``, or None for a generic refusal."""
        return self._unsupported_message

    @property
    def proposed(self) -> "PlannerAnalysis | None":
        """Return the ready reading the Manager may confirm (#120), or None."""
        return self._proposed

    def with_proposal(self, candidate: "PlannerAnalysis | None") -> Self:
        """Return a copy carrying ``candidate`` as the proposed reading.

        Args:
            candidate: Ready single-metric ``query_metric`` analysis, or None to drop the proposal.

        Returns:
            A copy of this analysis; fields and other private state are unchanged.
        """
        copy = self.model_copy()
        copy._proposed = candidate
        return copy

    @property
    def amount(self) -> ManagerAmount | None:
        """Return the amount the Manager adds to / subtracts from the result, or None."""
        return self._amount

    @property
    def asked_range(self) -> AskedRange | None:
        """Return the range the Manager asked for when only its latest periods were kept, or None."""
        return self._asked_range

    def with_asked_range(self, asked: AskedRange | None) -> Self:
        """Return a copy carrying ``asked``; fields and other private state are unchanged."""
        copy = self.model_copy()
        copy._asked_range = asked
        return copy

    def with_amount(self, amount: ManagerAmount | None) -> Self:
        """Return a copy carrying ``amount``; fields and other private state are unchanged."""
        copy = self.model_copy()
        copy._amount = amount
        return copy


@dataclass(frozen=True)
class PlannerRun:
    analysis: PlannerAnalysis
    attempts: int
    validation_errors: tuple[str, ...]
    answer: str | None = None  # câu trả lời thô của LLM đã được nhận (question_frames.py nhớ lại); None = không gọi LLM


class PlannerError(RuntimeError):
    """Sanitized technical failure for the caller's HTTP 500 handling."""

    def __init__(self, reason: str, attempts: int, validation_errors: tuple[str, ...] = ()):
        super().__init__(reason)
        self.attempts = attempts
        self.validation_errors = validation_errors


class RefusalVerification(BaseModel):
    """Second opinion on a cheap-model refusal (prompts/refusal_verifier.md, flag PLANNER_REFUSAL_VERIFIER)."""

    model_config = ConfigDict(extra="forbid", strict=True)

    verdict: Literal["out_of_scope", "needs_info"]
    reason: str | None = None


class MetricVerification(BaseModel):
    """Verifier verdict on the Planner's chosen metric (prompts/metric_verifier.md).

    Tên class giữ nguyên: eval/planner_runtime.py nhận diện lượt verifier qua decoder này.
    """

    model_config = ConfigDict(extra="forbid", strict=True)

    verdict: Literal["match", "other_metric", "unclear"]
    metric: str | None
    quote: str | None  # chỉ để log; không còn bắt phải là chuỗi con liền của câu hỏi
