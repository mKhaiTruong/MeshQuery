"""B-owned parameters. These objects are never executable QueryPlan operations."""

import re
import unicodedata
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from src.agents.query_registry import METRIC_REGISTRY

ThresholdOperator = Literal["gt", "gte", "lt", "lte", "eq"]
# Đơn vị tiền: 1 nguồn cho THRESHOLD, plan_revision, _OUTSIDE_METRIC_SCOPE, guard arithmetic (bản bỏ dấu).
MONEY_UNITS = {"triệu": 1_000_000, "tỷ": 1_000_000_000, "nghìn": 1000, "ngàn": 1000, "vnd": 1, "đồng": 1, "k": 1000}
UNIT_WORDS = "|".join([*MONEY_UNITS, "lần"])
# Đơn vị (tuỳ chọn) ngay sau con số, rồi không dính chữ / ngày / phần trăm / số lẻ tiếp theo.
AMOUNT_UNIT = rf"(?P<unit>{UNIT_WORDS})?(?![\w/%:-]|[.,]\d)"
# "top 3" or a bare "3 chiến dịch". The keyword branch consumes the number first,
# so "top 3 chiến dịch" still yields a single match. A bare count is rejected when it
# follows "/" or a digit (dates like "31/10"), a period word ("tháng 10") or a set
# word ("trong 3 chiến dịch" = among 3, not top 3). Whitespace is normalised to one
# space before matching because lookbehinds must have a fixed width.
RANK_LIMIT = re.compile(
    r"(?:\b(?:top|bottom|xếp hạng)\s+"
    r"|\b(?<![/\d])(?<!tháng )(?<!tuần )(?<!quý )(?<!năm )(?<!ngày )(?<!kỳ )(?<!trong )(?<!giữa )"
    r"(?=\d{1,3} (?:chiến dịch|campaign)\b))"
    r"(\d{1,3})(?!\w)"
)
THRESHOLD = re.compile(
    # Multi-word phrases come first: the leftmost match wins, so "ít hơn", "không hơn"
    # and "không vượt quá" must be listed or "hơn" / "vượt quá" would match inside them.
    # Without the "... hoặc bằng" phrases, "lớn hơn hoặc bằng 2" would only match "bằng 2" (eq).
    r"(?P<operator>>=|<=|>|<|=|\b(?:lớn hơn hoặc bằng|cao hơn hoặc bằng|"
    r"nhỏ hơn hoặc bằng|thấp hơn hoặc bằng|ít hơn hoặc bằng|không vượt quá|không dưới|không quá|không hơn|ít nhất|ít hơn|"
    r"tối thiểu|tối đa|lớn hơn|nhỏ hơn|cao hơn|thấp hơn|vượt quá|vượt|hơn|từ|trên|dưới|bằng)\b)\s*"
    r"(?P<number>-?\d{1,15}(?:[.,]\d{1,6})?)\s*"
    + AMOUNT_UNIT
)
OPERATORS = {
    ">": "gt", "lớn hơn": "gt", "cao hơn": "gt", "trên": "gt", "vượt quá": "gt", "vượt": "gt", "hơn": "gt",
    ">=": "gte", "lớn hơn hoặc bằng": "gte", "cao hơn hoặc bằng": "gte",
    "ít nhất": "gte", "tối thiểu": "gte", "từ": "gte", "không dưới": "gte",
    "<": "lt", "nhỏ hơn": "lt", "thấp hơn": "lt", "dưới": "lt", "ít hơn": "lt",
    "<=": "lte", "nhỏ hơn hoặc bằng": "lte", "thấp hơn hoặc bằng": "lte", "ít hơn hoặc bằng": "lte",
    "tối đa": "lte", "không quá": "lte", "không vượt quá": "lte", "không hơn": "lte",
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
BARE_OPERATORS = frozenset({"hơn", "vượt"})
# Văn nói về tiền, viết lại thành dạng THRESHOLD đọc được (chạy trên chuỗi đã normalize_text).
_SPOKEN_MONEY = (
    # "5.000.000đ" → "5000000 đồng": có đơn vị nên dấu chấm chỉ có thể là dấu ngăn hàng nghìn; chính app cũng viết tiền kiểu này.
    (re.compile(r"(?<![\w.,])(\d{1,3}(?:[.,]\d{3})+|\d{1,15})\s*(?:đ|đồng|vnd)(?!\w)"), lambda match: f"{re.sub(r'[.,]', '', match[1])} đồng"),
    # "1 tỷ rưỡi" → "1.5 tỷ"
    (re.compile(r"(?<![\w.,])(\d{1,15})\s*(tỷ|triệu)\s+rưỡi(?!\w)"), r"\1.5 \2"),
    # "1 tỷ 2" → "1.2 tỷ" (chữ số lẻ ngay sau đơn vị, không kèm đơn vị khác)
    (
        re.compile(
            r"(?<![\w.,])(\d{1,15})\s*(tỷ|triệu)\s+(\d{1,3})"
            r"(?![\w%/:-]|[.,]\d|\s*(?:triệu|tỷ|nghìn|ngàn|k|tr|củ|vnd|đồng)(?!\w))"
        ),
        r"\1.\3 \2",
    ),
    # "90 củ" / "450tr" → "90 triệu" / "450 triệu"
    (re.compile(r"(?<![\w.,])(\d{1,15}(?:[.,]\d{1,6})?)\s*(?:củ|tr)(?!\w)"), r"\1 triệu"),
)
# "dưới 2, bằng 2 cũng lấy" / "kể cả bằng": toán tử nghiêm thành toán tử bao gồm.
_INCLUSIVE_HINT = re.compile(
    # Dấu câu chỉ chặn khi là ranh giới câu (theo sau là khoảng trắng / hết chuỗi), không chặn "1.8".
    r"\bbằng\b(?:(?![.;!?](?:\s|$)).){0,40}?\bcũng\s+(?:(?:phải|được|vẫn)\s+)?(?:lấy|xuất\s+hiện|tính)\b|\bkể\s+cả\s+bằng\b"
)
INCLUSIVE_OF = {"lt": "lte", "gt": "gte"}


def normalize_text(question: str) -> str:
    """Return the question in NFC, casefolded, with single spaces."""
    return " ".join(unicodedata.normalize("NFC", question).casefold().split())


def normalize_money(text: str) -> str:
    """Rewrite spoken VND amounts into the "<number> <unit>" form ``extract_threshold`` reads.

    Handles "5.000.000đ" (5000000 đồng), "1 tỷ 2" (1.2 tỷ), "1 tỷ rưỡi" (1.5 tỷ), "90 củ" (90 triệu)
    and "450tr" (450 triệu). Other text is returned normalized (NFC, casefolded, single spaces).

    Args:
        text: Raw feedback or question text.

    Returns:
        The normalized text with spoken amounts rewritten, e.g. "trên 1.2 tỷ" for "Trên 1 tỷ 2".
    """
    text = normalize_text(text)
    for pattern, replacement in _SPOKEN_MONEY:
        text = pattern.sub(replacement, text)
    return text


def unit_fits(unit: str | None, *, ratio: bool) -> bool:
    """Return whether a threshold unit word fits the metric kind.

    Ratio metrics take no unit or "lần"; money metrics need a ``MONEY_UNITS`` word.
    """
    return unit in {None, "lần"} if ratio else unit in MONEY_UNITS


def scaled_value(number: str, unit: str | None) -> Decimal:
    """Return ``number`` times its unit ("1.2", "tỷ" → 1200000000), without a trailing ".0".

    Args:
        number: Digits with an optional "." / "," decimal part.
        unit: A ``MONEY_UNITS`` key, "lần", or None (multiplier 1).
    """
    value = Decimal(number.replace(",", ".")) * MONEY_UNITS.get(unit, 1)
    return value.quantize(Decimal(1)) if value == value.to_integral_value() else value


def inclusive_operator_hint(text: str) -> re.Match[str] | None:
    """Return the phrase saying the boundary value is included, if any.

    "bằng … cũng lấy / xuất hiện / tính" and "kể cả bằng" turn a strict operator into
    an inclusive one (lt → lte, gt → gte). ``text`` must already be normalized.
    """
    return _INCLUSIVE_HINT.search(text)


class RankingParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    limit: int = Field(strict=True, ge=1, le=100)
    direction: Literal["asc", "desc"]


class ThresholdParameters(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    operator: ThresholdOperator
    value: Decimal = Field(allow_inf_nan=False)
    unit: Literal["VND", "ratio"]


# "chiến dịch nào chi nhiều nhất": số ít + so sánh nhất = top 1. "những / các chiến dịch nào" là số nhiều → vẫn hỏi số lượng.
_ONE_CAMPAIGN = re.compile(r"(?<!những )(?<!các )(?<!mấy )\b(?:chiến dịch|campaign|camp)(?: quảng cáo)? nào\b")
# "nhiều / ít … nhất" ("tiêu nhiều tiền quảng cáo nhất"), "tốn / ngốn / đốt (tiền) nhất"; "ít nhất 5 triệu" là ngưỡng, không phải chiều xếp.
_MOST = re.compile(r"\b(?:top|cao nhất|lớn nhất|giảm dần|nhiều(?: \w+){0,3} nhất|(?:tốn|ngốn|đốt)(?: (?!ít\b)\w+){0,2} nhất)\b")
_LEAST = re.compile(r"\b(?:bottom|thấp nhất|nhỏ nhất|tăng dần|ít(?: \w+){0,3} nhất(?! \d))\b")


def extract_ranking(question: str) -> RankingParameters | None:
    """Extract a top-N campaign ranking from a Ticket question.

    Accepts "top/bottom/xếp hạng <n>", a bare "<n> chiến dịch|campaign" or the singular
    "chiến dịch nào … nhất" (limit 1), plus exactly one direction phrase. Anything
    ambiguous returns None so the Planner asks back.

    Args:
        question: Raw Ticket question, in any Unicode normalisation form.

    Returns:
        The ranking, e.g. ``RankingParameters(limit=3, direction="asc")`` for
        "3 chiến dịch có chi phí thấp nhất", or None when there is not exactly one
        limit in 1..100 and one direction.
    """
    question = normalize_text(question)
    limits = RANK_LIMIT.findall(question)
    if not limits and _ONE_CAMPAIGN.search(question):
        limits = ["1"]
    ascending, descending = bool(_LEAST.search(question)), bool(_MOST.search(question))
    if len(limits) != 1 or not 1 <= int(limits[0]) <= 100 or ascending == descending:
        return None
    return RankingParameters(limit=int(limits[0]), direction="asc" if ascending else "desc")


def ranking_buttons(question: str) -> list[str]:
    """Answers that complete a ranking whose size or direction is missing; only those that then read as one clear ranking.

    Example: "xếp hạng campaign" → "5 chiến dịch cao nhất", …; "chi phí thấp nhất" → only "… thấp nhất"; "xếp hạng 7" → "Cao nhất", "Thấp nhất".
    """
    if extract_ranking(question) is not None:
        return []
    sized = [f"{size} chiến dịch {direction} nhất" for size, direction in ((5, "cao"), (5, "thấp"), (10, "cao"), (10, "thấp"))]
    return [answer for answer in ("Cao nhất", "Thấp nhất", *sized) if extract_ranking(f"{question}\n{answer}") is not None][:4]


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
    question = normalize_money(question)
    inclusive = inclusive_operator_hint(question)
    if inclusive:
        # Bỏ cụm "bằng … cũng lấy" để chữ "bằng" trong đó không bị đọc thành toán tử eq thứ hai.
        question = question[:inclusive.start()] + " " + question[inclusive.end():]
    matches = [
        match for match in THRESHOLD.finditer(question)
        if match["operator"] not in BARE_OPERATORS or match["unit"] in MONEY_UNITS
    ]
    if len(matches) != 1:
        return None
    match = matches[0]
    if _NEGATION_BEFORE.search(question, 0, match.start()) or _RANGE_UPPER_BOUND.match(question, match.end()):
        return None
    unit, number, operator = match["unit"], match["number"], match["operator"]
    ratio = bool(METRIC_REGISTRY[metric].inputs)
    if not unit_fits(unit, ratio=ratio):
        return None
    operator = OPERATORS[operator]
    if inclusive:
        operator = INCLUSIVE_OF.get(operator, operator)
    return ThresholdParameters(
        operator=operator, value=scaled_value(number, unit),
        unit="ratio" if ratio else "VND",
    )


SHORTEST_SERIES = 2  # "chi phí t10 đến t11": từng tháng + tổng (Khuê 2026-12-27); câu "xu hướng" vẫn cần 3 (capability.periods)


def trend_windows(
    start: date, end: date, grain: Literal["month", "week"], *, minimum: int, maximum: int
) -> list[tuple[date, date]]:
    """Return complete, contiguous buckets within a bounded, explicit range."""
    if (grain == "week" and start.weekday() != 0) or (grain == "month" and start.day != 1):
        return []
    windows = []
    while start < end and len(windows) < maximum:
        next_start = _next_period_start(start, grain)
        windows.append((start, next_start))
        start = next_start
    return windows if start == end and len(windows) >= minimum else []


def _next_period_start(start: date, grain: Literal["month", "week"]) -> date:
    if grain == "week":
        return start + timedelta(days=7)
    return date(start.year + 1, 1, 1) if start.month == 12 else date(start.year, start.month + 1, 1)


def is_full_grain_period(start: date, end: date, grain: Literal["month", "week"]) -> bool:
    """Return whether ``[start, end)`` is exactly one whole period of ``grain``.

    A month runs from day 1 to day 1 of the next month; a week from a Monday to
    the Monday 7 days later. "01/10 → 16/10" or a single day is not a whole month.
    """
    if (grain == "week" and start.weekday() != 0) or (grain == "month" and start.day != 1):
        return False
    return end == _next_period_start(start, grain)
