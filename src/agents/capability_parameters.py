"""B-owned parameters. These objects are never executable QueryPlan operations."""

import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.agents.query_registry import METRIC_REGISTRY

ThresholdOperator = Literal["gt", "gte", "lt", "lte", "eq"]
# "top 3" or a bare "3 chiến dịch". The keyword branch consumes the number first,
# so "top 3 chiến dịch" still yields a single match. A bare count right after a
# period word ("tháng 10 chiến dịch") is a period number, not a limit.
_RANK_LIMIT = re.compile(
    r"(?:\b(?:top|bottom|xếp hạng)\s+"
    r"|\b(?<!tháng\s)(?<!tuần\s)(?<!quý\s)(?<!năm\s)(?=\d{1,3}\s+(?:chiến dịch|campaign)\b))"
    r"(\d{1,3})(?!\w)"
)
_THRESHOLD = re.compile(
    # Multi-word phrases come first: the leftmost match wins, so "ít hơn", "không hơn"
    # and "không vượt quá" must be listed or "hơn" / "vượt quá" would match inside them.
    r"(?P<operator>>=|<=|>|<|=|\b(?:không vượt quá|không dưới|không quá|không hơn|ít nhất|ít hơn|"
    r"tối thiểu|tối đa|lớn hơn|nhỏ hơn|cao hơn|thấp hơn|vượt quá|vượt|hơn|từ|trên|dưới|bằng)\b)\s*"
    r"(?P<number>-?\d{1,15}(?:[.,]\d{1,6})?)\s*"
    r"(?P<unit>triệu|tỷ|nghìn|ngàn|vnd|đồng|k|lần)?(?![\w/%:-]|[.,]\d)"
)
_OPERATORS = {
    ">": "gt", "lớn hơn": "gt", "cao hơn": "gt", "trên": "gt", "vượt quá": "gt", "vượt": "gt", "hơn": "gt",
    ">=": "gte", "ít nhất": "gte", "tối thiểu": "gte", "từ": "gte", "không dưới": "gte",
    "<": "lt", "nhỏ hơn": "lt", "thấp hơn": "lt", "dưới": "lt", "ít hơn": "lt",
    "<=": "lte", "tối đa": "lte", "không quá": "lte", "không vượt quá": "lte", "không hơn": "lte",
    "=": "eq", "bằng": "eq",
}
# "từ 10 đến 50 triệu" is a range, not a single threshold; range filters are unsupported.
_RANGE_UPPER_BOUND = re.compile(r"\s*(?:đến|tới)\s*-?\d")
_MONEY_UNITS = {"triệu": 1_000_000, "tỷ": 1_000_000_000, "nghìn": 1000, "ngàn": 1000, "k": 1000, "vnd": 1, "đồng": 1}


class RankingParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    limit: int = Field(strict=True, ge=1, le=100)
    direction: Literal["asc", "desc"]


class ThresholdParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    operator: ThresholdOperator
    value: Decimal = Field(allow_inf_nan=False)
    unit: Literal["VND", "ratio"]


def extract_ranking(question: str) -> RankingParameters | None:
    question = question.casefold()
    limits = _RANK_LIMIT.findall(question)
    ascending = bool(re.search(r"\b(?:bottom|thấp nhất|tăng dần)\b", question))
    descending = bool(re.search(r"\b(?:top|cao nhất|giảm dần)\b", question))
    if len(limits) != 1 or not 1 <= int(limits[0]) <= 100 or ascending == descending:
        return None
    return RankingParameters(limit=int(limits[0]), direction="asc" if ascending else "desc")


def extract_threshold(question: str, metric: str) -> ThresholdParameters | None:
    question = question.casefold()
    matches = list(_THRESHOLD.finditer(question))
    if len(matches) != 1:
        return None
    match = matches[0]
    if _RANGE_UPPER_BOUND.match(question, match.end()):
        return None
    unit, number, operator = match["unit"], match["number"], match["operator"]
    ratio = bool(METRIC_REGISTRY[metric].inputs)
    if (ratio and unit not in {None, "lần"}) or (not ratio and unit == "lần"):
        return None
    # A separator followed by three digits without a unit is ambiguous for currency.
    if unit is None and not ratio and re.search(r"[.,]\d{3}$", number):
        return None
    return ThresholdParameters(
        operator=_OPERATORS[operator], value=Decimal(number.replace(",", ".")) * _MONEY_UNITS.get(unit, 1),
        unit="ratio" if ratio else "VND",
    )


def trend_windows(
    start: date, end: date, grain: Literal["month", "week"], *, minimum: int, maximum: int
) -> list[tuple[date, date]]:
    """Return complete, contiguous buckets within a bounded, explicit range."""
    if (grain == "week" and start.weekday() != 0) or (grain == "month" and start.day != 1):
        return []
    windows = []
    while start < end and len(windows) < maximum:
        if grain == "week":
            next_start = start + timedelta(days=7)
        elif start.month == 12:
            next_start = date(start.year + 1, 1, 1)
        else:
            next_start = date(start.year, start.month + 1, 1)
        windows.append((start, next_start))
        start = next_start
    return windows if start == end and len(windows) >= minimum else []
