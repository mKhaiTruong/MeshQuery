"""Plan revision: LLM change schema and filler-word helper (split from plan_revision.py, which re-exports it)."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.agents.capability_parameters import AMOUNT_UNIT


def _filler(*words: str, punct: bool = True) -> re.Pattern[str]:
    """Build a fast-path filler regex: whitespace, optional ``:`` / ``=`` and the given words.

    Each repetition eats ONE whitespace or one word, so after ``_only_filler`` collapses
    whitespace the fullmatch stays linear (no nested ``\\s+`` inside ``*`` → no ReDoS).
    """
    punctuation = r"|[:=]" if punct else ""
    return re.compile(rf"(?:\s{punctuation}|(?:{'|'.join(words)})(?!\w))*", re.IGNORECASE)
# Phần số + đơn vị của THRESHOLD (capability_parameters), không có toán tử.
_THRESHOLD_VALUE = re.compile(
    r"(?<![\w.,])(?P<number>\d{1,15}(?:[.,]\d{1,6})?)\s*"
    + AMOUNT_UNIT
)
_EDIT_CLAUSE_SPLIT = re.compile(
    r"[;\n]|\s+nhưng\s+|(?:,\s*|\s+và\s+)"
    r"(?=(?:chỉ|đổi|giữ|không|loại|bỏ|xóa|xoá|thay|gỡ|kỳ|metric|ngưỡng)\b)"
)


class _ExclusionChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    action: Literal["add", "remove", "replace", "clear"]
    channels: list[str] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def check_channels(self):
        if (self.action == "clear") != (self.channels is None):
            raise ValueError("invalid_exclusion_change")
        return self


class _RankingChange(BaseModel):
    """Top N / sort edit for ``rank_metric``; a part left as None keeps the baseline."""

    model_config = ConfigDict(extra="forbid", strict=True)

    limit: str | None = None
    direction: Literal["asc", "desc"] | None = None

    @model_validator(mode="after")
    def check_not_empty(self):
        if self.limit is None and self.direction is None:
            raise ValueError("empty_ranking_change")
        return self


class _ThresholdChange(BaseModel):
    """Value filter edit for ``filter_metric``; a part left as None keeps the baseline."""

    model_config = ConfigDict(extra="forbid", strict=True)

    operator: Literal["gt", "gte", "lt", "lte"] | None = None
    value: str | None = None

    @model_validator(mode="after")
    def check_not_empty(self):
        if self.operator is None and self.value is None:
            raise ValueError("empty_threshold_change")
        return self


class _RevisionChanges(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    channels: list[str] | None = Field(default=None, min_length=1)
    exclude_channels: _ExclusionChange | None = None
    period: str | None = None
    compare_period: str | None = None
    metric: str | None = None
    low_ratio: str | None = None
    ranking: _RankingChange | None = None
    threshold: _ThresholdChange | None = None


class _RevisionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["ready", "needs_clarification", "unsupported"]
    changes: _RevisionChanges | None = None
