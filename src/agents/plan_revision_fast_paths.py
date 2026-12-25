"""Plan revision: deterministic fast paths that skip the LLM (split from plan_revision.py, which re-exports it)."""

import re
from typing import Any

from pydantic import ValidationError

from src.agents.capability_parameters import (
    BARE_OPERATORS,
    MONEY_UNITS,
    RANK_LIMIT,
    THRESHOLD,
    RankingParameters,
    ThresholdParameters,
    extract_threshold,
    normalize_money,
    normalize_text,
    scaled_value,
    unit_fits,
)
from src.agents.capability_registry import CAPABILITY_REGISTRY
from src.agents.plan_revision_apply import _merge_revision
from src.agents.plan_revision_models import _THRESHOLD_VALUE, _filler
from src.agents.plan_revision_signals import _ratio_number
from src.agents.planner import (
    PERIOD_TOKEN,
    AnalysisFilters,
    PlannerAnalysis,
    PlannerTicket,
    channel_filter_issue,
    channel_names_pattern,
    explicit_low_ratio,
    read_channel_scope,
    resolve_periods,
    resolve_trend_range,
)
from src.agents.planner_patterns import _strip_accents
from src.agents.planner_periods import asks_in_weeks, joins_range
from src.agents.query_registry import (
    CHANNEL_ALIASES,
    METRIC_REGISTRY,
    PlannerIntent,
    catalog_channel,
    normalize_channels,
)

# Phần còn lại của góp ý sau khi bỏ phần đã nhận diện: chỉ được là chữ đệm, sót chữ khác → gọi LLM.
_EDIT_VERBS = ("đổi", "thành", "sang")
# So trên bản bỏ dấu ("doi sang thang 11/2026"): cả câu chỉ còn mấy chữ này + 1 kỳ thì thiếu dấu cũng không hiểu khác được.
_FAST_PERIOD_FILLER = _filler(
    "doi", "thanh", "sang", "qua", "chuyen", "sua", r"ky(?:\s+chinh)?", r"thoi\s+gian", "ve", "tu", "den", "het", "lai", "cho", "lay", "xem",
    "minh", "giup", "nhe", "nha", "di", "a", "change", "to",
)
_FAST_EXCLUDE_FILLER = _filler(r"bỏ(?:\s+qua)?", "loại", r"không\s+tính", "ra", "kênh", punct=False)
_FAST_RATIO_FILLER = _filler(
    *_EDIT_VERBS, "ngưỡng", r"t[ỷỉ]\s+lệ\s+thấp", r"tiêu\s+chí\s+thấp", r"low[_ ]ratio"
)
_FAST_RANK_FILLER = _filler(*_EDIT_VERBS, "lấy", "xếp", r"chiến\s+dịch", "campaign")
_FAST_THRESHOLD_FILLER = _filler(*_EDIT_VERBS, "ngưỡng", "chỉ", "lấy")
_RATIO_NUMBER = re.compile(r"\d+(?:[.,]\d+)?\s*%?")
_LOW_RATIO_LABEL = re.compile(r"tỷ\s+lệ\s+thấp", re.IGNORECASE)
_RANK_DIRECTIONS = {
    "tăng dần": "asc", "thấp nhất": "asc", "nhỏ nhất": "asc",
    "giảm dần": "desc", "cao nhất": "desc", "lớn nhất": "desc",
}
_RANK_DIRECTION = re.compile(r"\b(" + "|".join(_RANK_DIRECTIONS) + r")\b")


def _only_filler(filler: re.Pattern[str], text: str) -> bool:
    """Return whether ``text`` is only filler words, after collapsing whitespace.

    Each filler regex matches ONE whitespace per repetition; collapsing runs of spaces /
    newlines first keeps fullmatch linear (a nested ``(?:\\s+|...)*`` backtracks
    exponentially on long whitespace followed by a stray word, blocking the event loop).
    """
    return filler.fullmatch(" ".join(text.split())) is not None


def _with_filters(baseline: PlannerAnalysis, **changes: Any) -> PlannerAnalysis | None:
    """Merge filter ``changes`` into ``baseline``; None (fall back to the LLM) if they are invalid."""
    try:
        revised_filters = AnalysisFilters.model_validate(baseline.filters.model_dump() | changes)
    except ValidationError:
        return None
    return _merge_revision(baseline, revised_filters, baseline.metrics)


def _period_fast_path(feedback: str, baseline: PlannerAnalysis) -> PlannerAnalysis | None:
    """Revise the main period in code when ``feedback`` only names a new period.

    Only for intents with a single period. Returns None (caller falls back to the LLM)
    when the feedback has any word besides period tokens and filler, or when the
    period cannot be read as one period or one contiguous range.
    """
    capability = CAPABILITY_REGISTRY[baseline.intent]
    if capability.periods == 2 or not PERIOD_TOKEN.search(feedback):
        return None
    if not _only_filler(_FAST_PERIOD_FILLER, _strip_accents(PERIOD_TOKEN.sub(" ", feedback))):
        return None
    # 1 token kỳ, hoặc 2 token dạng khoảng "X đến / tới Y". "từ X sang / thành Y" là đổi cũ → mới: để LLM.
    tokens = list(PERIOD_TOKEN.finditer(feedback))
    if len(tokens) > 2 or (len(tokens) == 2 and not joins_range(feedback[tokens[0].end():tokens[1].start()])):
        return None
    try:
        ticket = PlannerTicket(question=feedback)
        # Trend đọc thêm dạng "từ tháng 7/2026 đến tháng 9/2026" như lúc tạo ticket.
        if capability.max_periods is not None:
            target = resolve_trend_range(ticket)
        else:
            target, _ = resolve_periods(ticket, False)
    except (ValueError, OverflowError):
        return None
    if target is None:
        return None
    # Plan tháng đổi sang tuần (hoặc ngược lại) → đổi luôn đơn vị; khoảng ngày lẻ giữ đơn vị của plan đang mở.
    whole_months = target[0].day == target[1].day == 1
    grain = "week" if asks_in_weeks(feedback) else "month" if whole_months else baseline.filters.grain
    return _with_filters(baseline, grain=grain, period_start=target[0], period_end=target[1])


def _exclusion_fast_path(feedback: str, baseline: PlannerAnalysis) -> PlannerAnalysis | None:
    """Add channels to ``exclude_channels`` in code when ``feedback`` only excludes channels.

    Same as an LLM ``exclude_channels`` change with action ``add``. Returns None (caller
    falls back to the LLM) unless the feedback has exactly one exclude scope, no include
    scope, and only exclusion filler around the channel names.
    """
    # "Loại thêm Facebook" = "loại Facebook": đường này vốn chỉ thêm vào các kênh đã loại.
    feedback = re.sub(r"(?<!\w)(loại|bỏ)\s+thêm(?!\w)", r"\1", feedback, flags=re.IGNORECASE)
    scope = read_channel_scope(feedback, frozenset(CHANNEL_ALIASES))
    if scope is None or scope[0] or not scope[1]:
        return None
    text = re.sub(channel_names_pattern(scope[1]), " ", feedback.casefold())
    if not _only_filler(_FAST_EXCLUDE_FILLER, text):
        return None
    requested = normalize_channels(sorted({catalog_channel(name) for name in scope[1]})) or []
    if issue := channel_filter_issue(None, requested):
        return issue
    filters = baseline.filters.model_dump()
    excluded = normalize_channels((normalize_channels(filters["exclude_channels"]) or []) + requested)
    if issue := channel_filter_issue(normalize_channels(filters["channels"]), excluded):
        return issue
    return _with_filters(baseline, exclude_channels=excluded)


def _low_ratio_fast_path(feedback: str, baseline: PlannerAnalysis) -> PlannerAnalysis | None:
    """Change ``low_ratio`` in code when ``feedback`` only states a new ROAS threshold.

    Only for intents that allow ``low_ratio`` (UC03). Returns None (caller falls back to
    the LLM) when no single valid ratio is found or other words remain.
    """
    if not CAPABILITY_REGISTRY[baseline.intent].allows_low_ratio:
        return None
    try:
        low_ratio = explicit_low_ratio(feedback)
    except ValueError:
        return None
    numbers = list(_RATIO_NUMBER.finditer(feedback))
    if low_ratio is None and len(numbers) == 1 and _LOW_RATIO_LABEL.search(feedback):
        # "Đổi tỷ lệ thấp thành 0.8": RATIO_TOKEN đọc nhãn nhưng không nhận chữ nối "thành".
        number = numbers[0][0].replace(" ", "")
        value = _ratio_number(number.rstrip("%"), percent=number.endswith("%"))
        if not number.endswith("%") and not 0 < value < 1:
            return None
        low_ratio = float(value)
    if low_ratio is None or not _only_filler(_FAST_RATIO_FILLER, _RATIO_NUMBER.sub(" ", feedback)):
        return None
    return _with_filters(baseline, low_ratio=low_ratio)


def _ranking_fast_path(feedback: str, baseline: PlannerAnalysis) -> PlannerAnalysis | None:
    """Change top N and / or sort direction in code for a ``rank_metric`` plan.

    Reads only what the feedback mentions, like ``extract_ranking`` but per part:
    the limit when a count is given ("top 5", "5 chiến dịch"), the direction only
    from a direction word (tăng dần / giảm dần / cao nhất / thấp nhất / lớn nhất /
    nhỏ nhất). The other part stays from ``baseline``, so "Lấy top 5" keeps an
    ascending sort. Returns None (caller falls back to the LLM) otherwise.
    """
    if baseline.intent != PlannerIntent.RANK_METRIC or baseline.ranking is None:
        return None
    text = normalize_text(feedback)
    if re.search(r"\bbottom\b", text):  # "bottom" ngầm là tăng dần → để LLM hiểu.
        return None
    limits = RANK_LIMIT.findall(text)
    directions = {_RANK_DIRECTIONS[word] for word in _RANK_DIRECTION.findall(text)}
    if len(limits) > 1 or len(directions) > 1 or not (limits or directions):
        return None
    rest = _RANK_DIRECTION.sub(" ", RANK_LIMIT.sub(" ", text))
    if not _only_filler(_FAST_RANK_FILLER, rest):
        return None
    try:
        ranking = RankingParameters(
            limit=int(limits[0]) if limits else baseline.ranking.limit,
            direction=directions.pop() if directions else baseline.ranking.direction,
        )
    except ValidationError:
        return None
    return _merge_revision(baseline, baseline.filters, baseline.metrics, ranking=ranking)


def _threshold_fast_path(feedback: str, baseline: PlannerAnalysis) -> PlannerAnalysis | None:
    """Change the value filter in code for a ``filter_metric`` plan.

    Uses ``extract_threshold`` ("Chỉ lấy trên 300 triệu" → operator + value). Without
    an operator, "ngưỡng" plus exactly one number ("Ngưỡng 300 triệu", "Ngưỡng 2.5")
    keeps the baseline operator and changes only the value. Returns None (caller falls
    back to the LLM) when the unit differs from the baseline or other words remain.
    """
    if baseline.intent != PlannerIntent.FILTER_METRIC or baseline.threshold is None:
        return None
    text = normalize_money(feedback)
    metric = baseline.metrics[0]
    threshold = extract_threshold(text, metric)
    if threshold is not None:
        matches = [
            match for match in THRESHOLD.finditer(text)
            if match["operator"] not in BARE_OPERATORS or match["unit"] in MONEY_UNITS
        ]
        rest = text[:matches[0].start()] + " " + text[matches[0].end():]
    else:
        values = list(_THRESHOLD_VALUE.finditer(text))
        if len(values) != 1 or not re.search(r"\bngưỡng\b", text):
            return None
        unit, number = values[0]["unit"], values[0]["number"]
        ratio = bool(METRIC_REGISTRY[metric].inputs)
        if not unit_fits(unit, ratio=ratio):  # cùng luật đơn vị với extract_threshold
            return None
        threshold = ThresholdParameters(
            operator=baseline.threshold.operator,
            value=scaled_value(number, unit),
            unit="ratio" if ratio else "VND",
        )
        rest = text[:values[0].start()] + " " + text[values[0].end():]
    if threshold.unit != baseline.threshold.unit or not _only_filler(_FAST_THRESHOLD_FILLER, rest):
        return None
    return _merge_revision(baseline, baseline.filters, baseline.metrics, threshold=threshold)
