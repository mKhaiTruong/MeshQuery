"""Planner: roas gap threshold (split from planner.py, which re-exports it)."""

import logging
import re

from src.agents.capability_parameters import (
    OPERATORS,
    THRESHOLD,
    ThresholdParameters,
    extract_threshold,
)
from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import _QUERY_METRIC_COMPATIBILITY_LABELS, _ROAS_GAP_LABEL
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")
# Bằng chứng câu thật sự hỏi UC03 (ROAS gap): nhắc CẢ 2 loại ROAS, hoặc "ROAS gap" / "UC03", "chênh (lệch)",
# "lệch", hay đối lập "<tốt> … nhưng … <xấu>" ("trông lãi nhưng … lỗ" — planner_examples AR02_26/27, SYN_15).
# Đối lập chỉ tính khi câu KHÔNG nêu đúng một loại ROAS: "Chi phí cao nhưng ROAS báo cáo thấp", "ROAS báo cáo
# tháng 9 ổn nhưng tháng 10 kém" là chuyện của một ROAS. Không có bằng chứng → K16, J32 → hỏi lại.
# Chỉ để đếm bằng chứng: "theo attribution" là phía ROAS báo cáo (AR02_27 "nhìn hiệu quả theo attribution nhưng
# yếu theo ROAS đối soát"); không thêm vào _QUERY_METRIC_COMPATIBILITY_LABELS dùng chung.
_ROAS_GAP_BOTH_METRICS = tuple(
    re.compile(rf"(?<!\w)(?:{_QUERY_METRIC_COMPATIBILITY_LABELS[metric]}{extra})(?!\w)", re.IGNORECASE)
    for metric, extra in (("reported_roas", "|attribution"), ("reconciled_roas", ""))
)
_ROAS_GAP_WORDS = re.compile(r"(?<!\w)(?:uc03|chênh|lệch)(?!\w)", re.IGNORECASE)
# "2 loại roas", "cả hai roas", "các loại roas", "both roas" = cả ROAS báo cáo lẫn đối soát (HO1 K04).
_BOTH_ROAS = re.compile(
    r"(?<!\w)(?:(?:cả\s+)?(?:2|hai)|các|both)\s+(?:loại\s+|loai\s+|kiểu\s+)?roas(?!\w)", re.IGNORECASE,
)
_ROAS_GAP_CONTRAST = re.compile(
    r"(?<!\w)(?:cao|đẹp|hiệu\s+quả|lãi|tốt|ổn)(?!\w)[^.?!]{0,60}?(?<!\w)nhưng(?!\w)[^.?!]{0,80}?"
    r"(?<!\w)(?:thấp|hụt|yếu|lỗ|kém|tệ)(?!\w)",
    re.IGNORECASE,
)


# UC03 kèm ngưỡng ROAS tuyệt đối ("ROAS báo cáo trên 5 nhưng ROAS đối soát dưới 1", AR12): UC03 không lọc
# theo số tuyệt đối, chạy thẳng là lờ mất điều kiện → hỏi lại trước khi gọi LLM. "ngưỡng 60%" / số có % là
# low_ratio, số kèm đơn vị tiền là chuyện khác → không tính.
ROAS_GAP_STANDARD_CHIP = "Dùng chuẩn ROAS gap: ROAS báo cáo cao, ROAS đối soát < 70% ROAS báo cáo"
# Không mở đầu bằng "chỉ": guard kênh đọc "chỉ …" thành mệnh đề kênh (xem _ROAS_GAP_CHOICES).
_ROAS_FILTER_CHIP = "Lọc ROAS đối soát {symbol} {value}"
_ROAS_FILTER_CHIP_LINE = re.compile(r"^Lọc ROAS đối soát (?:<=|>=|<|>|=) \d+(?:[.,]\d+)?$", re.MULTILINE)
_ABSOLUTE_ROAS_OPERATORS = frozenset(OPERATORS) - {"từ", "bằng", "=", "hơn", "vượt"}
_OPERATOR_SYMBOL = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<=", "eq": "="}
_RATIO_WORD_BEFORE = re.compile(r"(?:ngưỡng|low[_ ]ratio|tỷ\s+lệ|tỉ\s+lệ)\s*[^\d\n]{0,12}$", re.IGNORECASE)
_RECONCILED_SIDE = re.compile(r"(?<!\w)(?:đối\s+soát|thực\s+tế|reconciled)(?!\w)", re.IGNORECASE)


def _absolute_roas_thresholds(text: str) -> list[re.Match[str]]:
    return [
        match for match in THRESHOLD.finditer(text)
        if match["operator"].casefold() in _ABSOLUTE_ROAS_OPERATORS
        and match["unit"] in {None, "lần"}
        and not _RATIO_WORD_BEFORE.search(text, 0, match.start())
    ]


def roas_gap_absolute_threshold_issue(question: str) -> "PlannerAnalysis | None":
    """Ask back when a ROAS-gap (UC03) question also sets an absolute ROAS number.

    Example: "ROAS báo cáo trên 5 nhưng ROAS đối soát dưới 1 tháng 10/2026" → chips
    ``[ROAS_GAP_STANDARD_CHIP, "Lọc ROAS đối soát < 1"]``. Skipped once a chip was clicked
    (a clarification line holds one) and for relative thresholds ("ngưỡng 60%").
    """
    first, *clarifications = question.split("\n")
    if any(line.strip() == ROAS_GAP_STANDARD_CHIP or _ROAS_FILTER_CHIP_LINE.match(line.strip())
           for line in clarifications):
        return None
    if not _has_roas_gap_evidence(first):
        return None
    matches = _absolute_roas_thresholds(first)
    if not matches:
        return None
    side = _RECONCILED_SIDE.search(first)
    after = [match for match in matches if side is not None and match.start() > side.start()]
    chosen = (after or matches)[-1 if not after else 0]
    chips = [ROAS_GAP_STANDARD_CHIP, _ROAS_FILTER_CHIP.format(
        symbol=_OPERATOR_SYMBOL[OPERATORS[chosen["operator"].casefold()]], value=chosen["number"],
    )]
    logger.info("planner_roas_gap_absolute_threshold")
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips)


def roas_filter_chip_threshold(question: str, metric: str) -> ThresholdParameters | None:
    """Read the threshold of a clicked "Lọc ROAS đối soát < 1" chip (the original question has two numbers)."""
    chips = _ROAS_FILTER_CHIP_LINE.findall(question)
    return extract_threshold(chips[-1], metric) if chips else None


def _named_roas_metrics(question: str) -> list[str]:
    """Return the ROAS metrics the question names by label, e.g. ``["reported_roas"]`` for "ROAS báo cáo"."""
    return [
        metric for metric, pattern in zip(("reported_roas", "reconciled_roas"), _ROAS_GAP_BOTH_METRICS, strict=True)
        if pattern.search(question)
    ]


def _has_roas_gap_evidence(question: str) -> bool:
    """Return whether the question itself asks for a ROAS gap (UC03), not a single ROAS.

    Examples: "campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp" and "phân tích
    ROAS gap" are evidence; "ROAS báo cáo còn được bao nhiêu" and "Chi phí cao nhưng ROAS
    báo cáo thấp" (one ROAS only) are not. "so sánh 2 loại roas" (no label named) is evidence.
    """
    named = len(_named_roas_metrics(question))
    return (
        named == 2
        or _ROAS_GAP_LABEL.search(question) is not None
        or _ROAS_GAP_WORDS.search(question) is not None
        or (named == 0 and _BOTH_ROAS.search(question) is not None)
        or (named != 1 and _ROAS_GAP_CONTRAST.search(question) is not None)
    )
