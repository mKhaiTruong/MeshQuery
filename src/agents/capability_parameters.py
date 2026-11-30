"""B-owned parameters. These objects are never executable QueryPlan operations."""

import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.agents.query_registry import METRIC_REGISTRY

ThresholdOperator = Literal["gt", "gte", "lt", "lte", "eq"]
# "top 3" or a bare "3 chiến dịch". The keyword branch consumes the number first,
# so "top 3 chiến dịch" still yields a single match. A bare count is rejected when it
# follows "/" or a digit (dates like "31/10"), a period word ("tháng 10") or a set
# word ("trong 3 chiến dịch" = among 3, not top 3). Whitespace is normalised to one
# space before matching because lookbehinds must have a fixed width.
_RANK_LIMIT = re.compile(
    r"(?:\b(?:top|bottom|xếp hạng)\s+"
    r"|\b(?<![/\d])(?<!tháng )(?<!tuần )(?<!quý )(?<!năm )(?<!ngày )(?<!kỳ )(?<!trong )(?<!giữa )"
    r"(?=\d{1,3} (?:chiến dịch|campaign)\b))"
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
# "từ 10 đến 50 triệu" / "5 triệu - 10 triệu" is a range, not a single threshold;
# range filters are unsupported.
_RANGE_UPPER_BOUND = re.compile(r"\s*(?:đến|tới|-|–|~)\s*-?\d")
# "không" before an operator that is not a listed phrase ("không vượt", "không thấp hơn")
# is a negation we do not interpret.
_NEGATION_BEFORE = re.compile(r"\bkhông\s*$")
# Bare "hơn" / "vượt" also appear in durations and counts ("hơn 3 tuần"); they only
# count as an operator when followed by a money unit.
_BARE_OPERATORS = frozenset({"hơn", "vượt"})
_MONEY_UNITS = {"triệu": 1_000_000, "tỷ": 1_000_000_000, "nghìn": 1000, "ngàn": 1000, "k": 1000, "vnd": 1, "đồng": 1}


def _normalize(question: str) -> str:
    """Return the question in NFC, casefolded, with single spaces."""
    return " ".join(unicodedata.normalize("NFC", question).casefold().split())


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
    """Extract a top-N campaign ranking from a Ticket question.

    Accepts "top/bottom/xếp hạng <n>" or a bare "<n> chiến dịch|campaign", plus exactly
    one direction phrase. Anything ambiguous returns None so the Planner asks back.

    Args:
        question: Raw Ticket question, in any Unicode normalisation form.

    Returns:
        The ranking, e.g. ``RankingParameters(limit=3, direction="asc")`` for
        "3 chiến dịch có chi phí thấp nhất", or None when there is not exactly one
        limit in 1..100 and one direction.
    """
    question = _normalize(question)
    limits = _RANK_LIMIT.findall(question)
    ascending = bool(re.search(r"\b(?:bottom|thấp nhất|tăng dần)\b", question))
    descending = bool(re.search(r"\b(?:top|cao nhất|giảm dần)\b", question))
    if len(limits) != 1 or not 1 <= int(limits[0]) <= 100 or ascending == descending:
        return None
    return RankingParameters(limit=int(limits[0]), direction="asc" if ascending else "desc")


def extract_threshold(question: str, metric: str) -> ThresholdParameters | None:
    """Extract a single value threshold for a metric from a Ticket question.

    Follows "when in doubt, return None": ranges, unlisted negations, unitless money
    values and unit mismatches all return None so the Planner asks back instead of
    filtering on a guessed condition.

    Args:
        question: Raw Ticket question, in any Unicode normalisation form.
        metric: Registered metric name; ratio metrics take an optional "lần" unit,
            money metrics require a money unit.

    Returns:
        The threshold, e.g. ``ThresholdParameters(operator="gte", value=Decimal("20000000"),
        unit="VND")`` for "từ 20 triệu", or None when the question does not contain
        exactly one unambiguous threshold.

    Raises:
        KeyError: If ``metric`` is not in METRIC_REGISTRY.
    """
    question = _normalize(question)
    matches = [
        match for match in _THRESHOLD.finditer(question)
        if match["operator"] not in _BARE_OPERATORS or match["unit"] in _MONEY_UNITS
    ]
    if len(matches) != 1:
        return None
    match = matches[0]
    if _NEGATION_BEFORE.search(question, 0, match.start()) or _RANGE_UPPER_BOUND.match(question, match.end()):
        return None
    unit, number, operator = match["unit"], match["number"], match["operator"]
    ratio = bool(METRIC_REGISTRY[metric].inputs)
    if (ratio and unit not in {None, "lần"}) or (not ratio and unit not in _MONEY_UNITS):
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
