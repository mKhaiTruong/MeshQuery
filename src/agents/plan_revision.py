"""Apply a Data Analyst's requested changes before Gate 1 approval."""

import json
import logging
import re
import unicodedata
from datetime import timedelta
from decimal import Decimal
from typing import Any, Literal

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.agents.capability_parameters import (
    BARE_OPERATORS,
    INCLUSIVE_OF,
    MONEY_UNITS,
    OPERATORS,
    RANK_LIMIT,
    THRESHOLD,
    RankingParameters,
    ThresholdParameters,
    extract_threshold,
    inclusive_operator_hint,
    normalize_money,
    normalize_text,
    scaled_value,
    trend_windows,
    unit_fits,
)
from src.agents.capability_registry import CAPABILITY_REGISTRY, CapabilityDefinition
from src.agents.guardrails import guardrails
from src.agents.plan_builder import PlanBuildError, PlanBuildResult, QueryValidator, build_query_plan
from src.agents.planner import (
    PERIOD_ROLE,
    PERIOD_TOKEN,
    TARGET_LABELS,
    AnalysisFilters,
    PlannerAnalysis,
    PlannerError,
    PlannerTicket,
    channel_filter_issue,
    channel_names_pattern,
    channel_wording_issue,
    explicit_low_ratio,
    explicit_period_roles,
    period_coverage_issue,
    read_channel_scope,
    resolve_periods,
    resolve_trend_range,
    run_classifier,
    ticket_periods,
)
from src.agents.prompts import load_prompt
from src.agents.query_registry import (
    CHANNEL_ALIASES,
    EXCLUSION_CHANNELS,
    METRIC_REGISTRY,
    PlannerIntent,
    canonical_channel,
    catalog_channel,
    normalize_channels,
)
from src.agents.template_selector import TemplateSelector
from src.models.schemas import OperationType, PlannerStatus, QueryKind, QueryPlan

logger = logging.getLogger("ai20k.plan_revision")

# Từ khóa hành động trên kênh, tìm (search) trong mệnh đề chứa tên kênh. Thứ tự quan trọng:
# cụm cụ thể được xét trước rồi che đi, để "chỉ loại" không bị đếm thành "chỉ" + "loại"
# và "không loại … nữa" (gỡ khỏi danh sách loại) không bị đếm thành "loại".
_CHANNEL_EDITS = {
    "clear": r"(?:bỏ|xóa|xoá)\s+(?:toàn\s+bộ|tất\s+cả)\s+(?:điều\s+kiện|bộ\s+lọc)\s+loại\s+trừ(?:\s+kênh)?",
    "replace": r"chỉ\s+loại(?:\s+trừ)?|(?:đổi|thay)\s+danh\s+sách\s+loại\s+trừ\s+(?:thành|sang|bằng)",
    "remove": r"(?:không|đừng|thôi|bỏ|gỡ|hủy|huỷ)\s+loại(?:\s+trừ)?|gỡ(?:\s+kênh)?",
    "add": (
        r"loại(?:\s+trừ)?|bỏ(?:\s+qua)?|ngoại\s+trừ|trừ"
        # "không tính", "không cần xét", văn nói không dấu "ko tinh"
        r"|(?:không|khong|ko|k)\s+(?:cần\s+|can\s+)?(?:tính|tinh|xét|xet)"
    ),
    "include": r"chỉ(?!\s+số)|riêng|giới\s+hạn\s+(?:ở|trong|vào)|đổi\s+kênh\s+sang|thay\s+kênh\s+bằng|only",
}


def _filler(*words: str, punct: bool = True) -> re.Pattern[str]:
    """Build a fast-path filler regex: whitespace, optional ``:`` / ``=`` and the given words.

    Each repetition eats ONE whitespace or one word, so after ``_only_filler`` collapses
    whitespace the fullmatch stays linear (no nested ``\\s+`` inside ``*`` → no ReDoS).
    """
    punctuation = r"|[:=]" if punct else ""
    return re.compile(rf"(?:\s{punctuation}|(?:{'|'.join(words)})(?!\w))*", re.IGNORECASE)


# Phần còn lại của góp ý sau khi bỏ phần đã nhận diện: chỉ được là chữ đệm, sót chữ khác → gọi LLM.
_EDIT_VERBS = ("đổi", "thành", "sang")
_FAST_PERIOD_FILLER = _filler(*_EDIT_VERBS, "chuyển", "sửa", r"kỳ(?:\s+chính)?", r"thời\s+gian", "về", "từ", "đến")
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
# Phần số + đơn vị của THRESHOLD (capability_parameters), không có toán tử.
_THRESHOLD_VALUE = re.compile(
    r"(?<![\w.,])(?P<number>\d{1,15}(?:[.,]\d{1,6})?)\s*"
    r"(?P<unit>triệu|tỷ|nghìn|ngàn|vnd|đồng|k|lần)?(?![\w/%:-]|[.,]\d)"
)
# Tín hiệu trong góp ý cho ranking / threshold: kết quả cuối phải khớp tín hiệu, kể cả phần LLM không trả.
_ASC_WORDS = re.compile(r"\b(?:ít|thấp|nhỏ)(?:\s+\w+){0,2}?\s+nhất\b|\btăng\s+dần\b")
_DESC_WORDS = re.compile(r"\b(?:nhiều|cao|lớn)(?:\s+\w+){0,2}?\s+nhất\b|\bgiảm\s+dần\b")
# "ít nhất 10" / "tối đa 10" là số lượng, không phải hướng sắp xếp.
_QUANTITY_BOUND = re.compile(r"\b(?:ít nhất|tối thiểu|nhiều nhất|tối đa)\s*\d")
# Từ vựng toán tử của extract_threshold (bỏ "bằng" / "=" vì hay là từ nối, bỏ "hơn" / "vượt" đứng trơ),
# thêm ký hiệu ≥ ≤ (dạng "… hoặc bằng" đã có sẵn trong OPERATORS).
_OPERATOR_OF = {
    word: operator for word, operator in OPERATORS.items() if operator != "eq" and word not in BARE_OPERATORS
} | {"≥": "gte", "≤": "lte"}
# Cụm dài khớp trước; chỉ tính khi ngay sau là một số ("trên Facebook", "từ tháng 9" không phải toán tử).
_OPERATOR_WORDS = re.compile(
    r"(?<!\w)(" + "|".join(re.escape(word) for word in sorted(_OPERATOR_OF, key=len, reverse=True)) + r")\s*(?=-?\d)"
)
# Nhãn vai trò kỳ ngay trước token kỳ, cho cả "kỳ gốc sang 2026-08" (planner chỉ nhận "là / : / =").
_ROLE_BEFORE = re.compile(
    rf"\b{PERIOD_ROLE}\s*(?:(?:là|:|=|sang|thành|về|bằng)\s*)?(?:(?:toàn\s+bộ|cả)\s+)?(?:từ\s+)?$", re.IGNORECASE
)
_RATIO_WORDS = re.compile(r"t[ỷỉ]\s+lệ|ngưỡng|low[_ ]ratio|tiêu\s+chí\s+thấp|%", re.IGNORECASE)
# Tên ngay sau từ khóa phạm vi kênh, cho guard kênh ngoài catalog ("Chỉ lấy Zalo").
_CHANNEL_NAME_AFTER_SCOPE = re.compile(
    r"(?<!\w)(?:chỉ(?:\s+(?:lấy|tính|dùng))?|riêng|loại(?:\s+(?:trừ|thêm))?|không\s+tính|ngoại\s+trừ|bỏ(?:\s+qua)?)"
    r"\s+(?P<label>kênh\s+)?(?P<name>[^\s,.;:!?]+)",
    re.IGNORECASE,
)
_METRIC_EDIT_PREFIX = (
    r"(?:(?:chỉ\s+)?(?:đổi|sửa|thay|dùng|đặt|chọn)\s+)?(?:metric|chỉ\s+số)(?:\s+|\s*[:=]\s*)(?:(?:sang|thành|bằng)\s+)?"
)
_NOT_CHANNEL_WORDS = frozenset({"top", "bottom", "roas", "metric"})
_CHANNEL_EDIT_PATTERNS = {action: re.compile(rf"(?<!\w)(?:{pattern})(?!\w)") for action, pattern in _CHANNEL_EDITS.items()}
_TRAILING_THOI = re.compile(r"(?<!\w)thôi(?!\w)")
_KEEP_CLAUSE = re.compile(r"\s*giữ\b", re.IGNORECASE)
# "đổi từ X sang / thành Y": phần sau chữ nối cuối là giá trị mới.
_NEW_VALUE_SPLIT = re.compile(r"(?<!\w)(?:sang|thành)(?!\w)", re.IGNORECASE)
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


_REVISION_SCHEMA = json.dumps(_RevisionResponse.model_json_schema())


def _clarification() -> PlannerAnalysis:
    return PlannerAnalysis(
        status=PlannerStatus.NEEDS_CLARIFICATION,
        suggestions=[
            "Nêu rõ trường cần sửa và giá trị mới. Với kỳ phân tích, ghi rõ năm và kỳ chính hay kỳ đối chiếu."
        ],
    )


def _trend_periods(capability: CapabilityDefinition, filters: AnalysisFilters) -> list | None:
    """Return the trend buckets of ``filters``, or None when the capability has no series or the range is invalid."""
    if capability.max_periods is None or None in (filters.period_start, filters.period_end, filters.grain):
        return None
    return trend_windows(
        filters.period_start, filters.period_end, filters.grain,
        minimum=capability.periods, maximum=capability.max_periods,
    ) or None


def _baseline_analysis(intent: PlannerIntent, args: dict[str, Any], current_plan: QueryPlan) -> PlannerAnalysis:
    """Rebuild the approved analysis from the plan's capability operation.

    Revise only applies a delta on top of this baseline, so metric, ranking,
    threshold, scope and trend series survive edits that do not touch them.

    Args:
        intent: The single capability intent found in the plan.
        args: Arguments of that capability's operation (the plan's last op).
        current_plan: The plan awaiting Gate 1 approval.

    Returns:
        A READY analysis equivalent to the one that built ``current_plan``.

    Raises:
        PlanBuildError: ``invalid_plan_metrics`` or ``invalid_capability_parameters``
            when the stored operation is malformed.
    """
    capability = CAPABILITY_REGISTRY[intent]
    if capability.required_metrics:
        metrics = [metric for metric in METRIC_REGISTRY if metric in capability.required_metrics]
    else:
        metrics = args.get("metrics") if capability.periods == 2 else [args.get("metric")]
        if (
            not isinstance(metrics, list)
            or len(metrics) != 1
            or not isinstance(metrics[0], str)
            or metrics[0] not in METRIC_REGISTRY
        ):
            raise PlanBuildError("invalid_plan_metrics")
    filters = AnalysisFilters.model_validate(
        current_plan.params.model_dump(include=set(AnalysisFilters.model_fields))
    )
    try:
        parameters: dict[str, Any] = {}
        if intent == PlannerIntent.QUERY_METRIC:
            parameters["metric_scope"] = args["scope"]
        elif intent == PlannerIntent.RANK_METRIC:
            parameters["ranking"] = RankingParameters(limit=args["limit"], direction=args["direction"])
        elif intent == PlannerIntent.FILTER_METRIC:
            if not isinstance(args["value"], str):
                raise TypeError("threshold_value_must_be_string")
            parameters["threshold"] = ThresholdParameters(
                operator=args["operator"], value=Decimal(args["value"]), unit=args["unit"]
            )
        if capability.max_periods is not None:
            parameters["trend_periods"] = _trend_periods(capability, filters)
        return PlannerAnalysis(
            status=PlannerStatus.READY,
            intent=intent,
            domains=current_plan.domains,
            metrics=metrics,
            filters=filters,
            **parameters,
        )
    except (KeyError, TypeError, ValueError, ArithmeticError):
        raise PlanBuildError("invalid_capability_parameters") from None


def _channel_in_feedback(name: str, feedback: str) -> bool:
    """Return whether ``feedback`` names this channel, directly or by an alias of the same channel."""
    canonical = canonical_channel(name)
    spellings = {name.casefold(), canonical} | {alias for alias, target in CHANNEL_ALIASES.items() if target == canonical}
    folded = " ".join(feedback.casefold().split())
    return any(re.search(rf"(?<!\w){re.escape(spelling)}(?!\w)", folded) for spelling in spellings)


def _llm_channel_names(changes: _RevisionChanges) -> list[str]:
    exclusion = changes.exclude_channels
    return [*(changes.channels or []), *((exclusion and exclusion.channels) or [])]


def _channel_actions(clause: str) -> set[str]:
    """Return the channel actions whose keywords appear in ``clause`` (casefolded)."""
    actions = set()
    for action, keyword in _CHANNEL_EDIT_PATTERNS.items():
        if keyword.search(clause):
            actions.add(action)
            clause = keyword.sub(" ", clause)
    # "TikTok thôi" = chỉ lấy TikTok; "Loại TikTok thôi" chỉ là 1 hành động loại.
    if not actions and _TRAILING_THOI.search(clause):
        actions.add("include")
    return actions


def _channel_edits_match(clauses: list[str], changes: _RevisionChanges) -> bool:
    """Check each channel edit against the action keywords around that channel in the feedback ``clauses``.

    Every mention of a catalog channel, or of a channel the LLM returned, is looked up in
    its clause: a clause with one action keyword must match the LLM action for that
    channel; a clause with conflicting keywords asks back; a clause with no keyword is a
    plain reference ("giữ nguyên kênh Facebook") and must not be edited.

    Returns:
        False (caller asks back) when an LLM edit is not backed by a matching keyword,
        a mentioned channel is edited by a different action, or the actions conflict.
    """
    exclusion = changes.exclude_channels
    expected: dict[str, set[str]] = {}
    if changes.channels is not None:
        expected["include"] = {canonical_channel(name) for name in normalize_channels(changes.channels) or []}
    if exclusion is not None:
        expected[exclusion.action] = {canonical_channel(name) for name in normalize_channels(exclusion.channels) or []}
    if "clear" in expected and not any("clear" in _channel_actions(clause) for clause in clauses):
        return False
    names = re.compile(channel_names_pattern(
        set(EXCLUSION_CHANNELS) | set(CHANNEL_ALIASES) | {name.casefold() for name in _llm_channel_names(changes)}
    ))
    seen: dict[str, set[str]] = {action: set() for action in expected}
    for clause in clauses:
        mentioned = {canonical_channel(name) for name in names.findall(clause)}
        if not mentioned:
            continue
        actions = _channel_actions(clause) - {"clear"}
        if len(actions) > 1:
            return False
        for name in mentioned:
            edited = {action for action, channels in expected.items() if name in channels}
            if not actions:
                if edited:
                    return False
                continue
            action = next(iter(actions))
            if edited != {action}:
                return False
            seen[action].add(name)
    return all(seen[action] == channels for action, channels in expected.items() if action != "clear")


def _metric_edit_matches(clauses: list[str], changes: _RevisionChanges) -> bool:
    """Return whether a metric edit is stated as its own clause ("đổi metric sang ad_spend")."""
    return changes.metric is None or any(
        re.fullmatch(_METRIC_EDIT_PREFIX + re.escape(changes.metric.casefold()), clause) for clause in clauses
    )


def _drop_kept_clauses(feedback: str) -> str:
    """Return ``feedback`` without clauses that keep a value ("giữ kỳ …"), joined by " ; "."""
    return " ; ".join(clause for clause in _EDIT_CLAUSE_SPLIT.split(feedback) if not _KEEP_CLAUSE.match(clause))


def _after_last_connector(text: str) -> str:
    """Return the part of ``text`` after the last "sang" / "thành" (the whole text if none)."""
    return _NEW_VALUE_SPLIT.split(text)[-1]


def _feedback_period(
    feedback: str, value: str, *, comparing: bool, trend: bool, role: str = "target"
) -> tuple | None:
    """Return the period an LLM ``value`` refers to, read from ``feedback`` itself.

    The LLM string is never trusted as the period ("2026-11-01" would be a single day).
    Clauses that keep a value ("giữ kỳ …") and tokens without a year ("thay vì tháng 10")
    are ignored. One complete period in the feedback → that period; several → only the
    one equal to the normalized ``value``. For a comparison, an explicit role label
    ("kỳ gốc", "kỳ chính") must agree.

    Returns:
        ``(start, end)``, or None when the period is missing or ambiguous.
    """
    text = _drop_kept_clauses(feedback)
    try:
        windows, _, _, _ = ticket_periods(PlannerTicket(question=text), comparing)
    except (ValueError, OverflowError):
        return None
    if comparing:
        return _labelled_period(text, role)
    # "đổi từ X sang / thành Y": kỳ sau chữ nối cuối là kỳ mới, kỳ trước đó là kỳ cũ.
    after = _after_last_connector(text)
    if trend:
        # Trend đọc khoảng như lúc tạo ticket ("tháng 7/2026 đến tháng 9/2026" = 1 khoảng 3 tháng).
        source = after if PERIOD_TOKEN.search(after) else text
        try:
            return resolve_trend_range(PlannerTicket(question=source))
        except (ValueError, OverflowError):
            return None
    if len(windows) == 1:
        return windows[0]
    if len(windows) >= 2 and after != text:
        try:
            later, _, _, _ = ticket_periods(PlannerTicket(question=after), False)
        except (ValueError, OverflowError):
            later = []
        if len(later) == 1:
            return later[0]
    try:
        normalized, partial, _, _ = ticket_periods(PlannerTicket(question=value), False)
    except (ValueError, OverflowError):
        return None
    if len(normalized) != 1 or partial or normalized[0] not in windows:
        return None
    return normalized[0]


def _labelled_period(text: str, role: str) -> tuple | None:
    """Return the one complete period labelled with ``role`` ("target" / "base") in ``text``.

    For a comparison the field the LLM filled must match the role label in the feedback
    ("kỳ gốc / đối chiếu" ↔ compare_period). Tokens without a year are skipped.

    Returns:
        ``(start, end)``, or None when that role has no labelled period, several, or the
        same period also carries the other role.
    """
    labelled: dict[str, set] = {"target": set(), "base": set()}
    for match in PERIOD_TOKEN.finditer(text):
        before = _ROLE_BEFORE.search(text[: match.start()])
        roles = set(explicit_period_roles(text, match))
        if before:
            roles.add("target" if " ".join(before["role"].casefold().split()) in TARGET_LABELS else "base")
        try:
            windows, partial, _, _ = ticket_periods(PlannerTicket(question=match[0]), False)
        except (ValueError, OverflowError):
            return None
        if len(windows) != 1 or partial:
            continue
        for found in roles:
            labelled[found].add(windows[0])
    mine = labelled[role]
    other = labelled["base" if role == "target" else "target"]
    if len(mine) != 1 or mine & other:
        return None
    return next(iter(mine))


def _ratio_number(number: str, *, percent: bool) -> Decimal:
    """Parse "0,65" / "65" (with ``percent``) into a Decimal ratio; range checks stay with the caller."""
    value = Decimal(number.replace(",", "."))
    return value / 100 if percent else value


def _feedback_low_ratio(feedback: str, value: str) -> float | None:
    """Parse the LLM ``low_ratio`` and keep it only when ``feedback`` states that number.

    Accepts the value as a decimal or a percentage on either side ("0.65" ↔ "65%").

    Returns:
        The ratio in (0, 1], or None when it cannot be parsed or is not in the feedback.
    """
    try:
        ratio = explicit_low_ratio(value)
    except ValueError:
        return None
    if ratio is None:
        match = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*(%)?\s*", value)
        if match is None:
            return None
        ratio = float(_ratio_number(match[1], percent=bool(match[2])))
    if not 0 < ratio <= 1:
        return None
    if not _RATIO_WORDS.search(feedback):
        return None
    stated = set()
    # Bỏ token kỳ trước: "1" trong "tháng 1/2026" không phải ngưỡng.
    for number, percent in re.findall(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(%)?", PERIOD_TOKEN.sub(" ", feedback)):
        stated.add(_ratio_number(number, percent=bool(percent)))
    return ratio if Decimal(str(ratio)) in stated else None


def _threshold_value(text: str, unit: Literal["VND", "ratio"]) -> Decimal | None:
    """Parse a threshold value copied from feedback, e.g. "450tr" or "1.8".

    Spoken amounts ("450tr", "1 tỷ 2") are rewritten by ``normalize_money`` first.

    Returns:
        The value in VND or as a ratio, or None when the text is not exactly one number
        whose unit fits ``unit`` (a money unit for VND; none or "lần" for ratio).
    """
    text = normalize_money(text)
    match = _THRESHOLD_VALUE.fullmatch(text)
    if match is None:
        return None
    word = match["unit"]
    if not unit_fits(word, ratio=unit == "ratio"):
        return None
    return scaled_value(match["number"], word)


def _signal_text(feedback: str) -> str:
    """Return the normalized part of ``feedback`` that states the new value.

    In "đổi từ X sang / thành Y" only Y is the request, so signals are read after the
    last "sang" / "thành".
    """
    return _after_last_connector(normalize_money(feedback))


def _operator_signals(feedback: str, current: str | None = None) -> set[str]:
    """Return the threshold operators stated in ``feedback`` (after the last "sang / thành").

    "bằng … cũng lấy" / "kể cả bằng" turns strict operators inclusive (lt → lte, gt → gte),
    so an LLM strict operator then disagrees and the caller asks back. When that phrase is
    the only signal ("bằng 3 cũng phải xuất hiện"), it makes the ``current`` operator inclusive.
    """
    text = _signal_text(feedback)
    found = {_OPERATOR_OF[word] for word in _OPERATOR_WORDS.findall(text)}
    if inclusive_operator_hint(text):
        if not found and current is not None:
            found = {current}
        found = {INCLUSIVE_OF.get(operator, operator) for operator in found}
    return found


def _direction_signals(feedback: str) -> set[str]:
    """Return the sort directions stated in ``feedback`` ("asc" / "desc"), ignoring quantity bounds."""
    text = _QUANTITY_BOUND.sub(" ", _signal_text(feedback))
    return {direction for direction, words in (("asc", _ASC_WORDS), ("desc", _DESC_WORDS)) if words.search(text)}


def _pick(llm: str | None, signals: set[str], current: str) -> str | None:
    """Resolve one field from the LLM value, the feedback signals and the baseline.

    Several signals, or an LLM value the feedback does not state → None (ask back). No
    LLM value → the single signal if any (a signal beats a stale baseline), else ``current``.
    """
    if len(signals) > 1 or (llm is not None and signals != {llm}):
        return None
    return llm if llm is not None else next(iter(signals), current)


def _agrees(signals: set[str], value: str) -> bool:
    """Return whether the feedback signals allow ``value``: at most one signal, and it is ``value``."""
    return signals <= {value}


def _revised_ranking(change: _RankingChange, feedback: str, current: RankingParameters) -> RankingParameters | None:
    """Merge an LLM ranking edit into ``current``; None when it is not grounded in ``feedback``."""
    limit = current.limit
    if change.limit is not None:
        if not re.fullmatch(r"\d{1,3}", change.limit.strip()):
            return None
        limit = int(change.limit)
    direction = _pick(change.direction, _direction_signals(feedback), current.direction)
    if direction is None:
        return None
    try:
        return RankingParameters(limit=limit, direction=direction)
    except ValidationError:
        return None


def _revised_threshold(
    change: _ThresholdChange, feedback: str, current: ThresholdParameters
) -> ThresholdParameters | None:
    """Merge an LLM threshold edit into ``current``; None when it is not grounded or cannot be parsed."""
    operator = _pick(change.operator, _operator_signals(feedback, current.operator), current.operator)
    if operator is None:
        return None
    value = current.value
    if change.value is not None:
        value = _threshold_value(change.value, current.unit)
        if value is None:
            return None
    return ThresholdParameters(operator=operator, value=value, unit=current.unit)


def _unknown_channel(feedback: str, known: set[str]) -> bool:
    """Return whether ``feedback`` scopes a channel that code cannot check ("Chỉ lấy Zalo").

    A name right after an include / exclude keyword counts as a channel when it is
    labelled "kênh" or capitalised. Names in the catalog, in ``known`` (channels the LLM
    returned or the plan already has, casefolded) and metric words are not unknown.
    """
    for match in _CHANNEL_NAME_AFTER_SCOPE.finditer(feedback):
        name = match["name"].strip(",.;:!?")
        if not name or not (match["label"] or name[0].isupper()):
            continue
        folded = name.casefold()
        if canonical_channel(folded) in EXCLUSION_CHANNELS or folded in _NOT_CHANNEL_WORDS or folded in METRIC_REGISTRY:
            continue
        if not any(folded == channel or channel.startswith(folded + " ") for channel in known):
            return True
    return False


def _feedback_signals_agree(feedback: str, baseline: PlannerAnalysis, final: PlannerAnalysis) -> bool:
    """Check that every signal stated in ``feedback`` is reflected in ``final``.

    Guards the LLM path against omissions: a field the LLM left out keeps its baseline
    value, so each signal is read by code and compared with the final analysis, whatever
    the LLM returned. Clauses that keep a value ("giữ …") are ignored. Like periods,
    value / operator / limit / direction / low_ratio are read only after the last
    "sang / thành" (``_signal_text``), so an old value stated before it does not count;
    numbers are read after removing period tokens.

    Returns:
        False (caller asks back) when a stated period, low_ratio, limit, direction,
        operator / value, metric code or channel scope differs from ``final``, a
        changed limit / value has no number in the feedback, or a channel named in the
        feedback (alias included) is in neither the final channels nor exclusions.
    """
    capability = CAPABILITY_REGISTRY[baseline.intent]
    filters = final.filters
    kept = _drop_kept_clauses(feedback)
    numbers_text = PERIOD_TOKEN.sub(" ", kept)
    # "Đổi ngưỡng từ 250 triệu thành 450tr": chỉ phần sau "thành" là giá trị mới.
    normalized = _signal_text(numbers_text)
    # Kỳ: kỳ đầy đủ trong góp ý phải là kỳ cuối.
    try:
        windows, _, _, _ = ticket_periods(PlannerTicket(question=kept), False) if kept.strip() else ([], [], None, {})
    except (ValueError, OverflowError):
        return False
    final_window = (filters.period_start, filters.period_end)
    if capability.periods == 2:
        for role, window in (("target", final_window), ("base", (filters.compare_start, filters.compare_end))):
            labelled = _labelled_period(kept, role)
            if labelled is not None and labelled != window:
                return False
        if any(window not in (final_window, (filters.compare_start, filters.compare_end)) for window in windows):
            return False
    elif windows:
        # Đưa kỳ cuối vào như "giá trị LLM": cùng luật chọn kỳ với đường LLM (1 kỳ / sau "sang" / khớp giá trị).
        label = f"{filters.period_start.isoformat()} đến {(filters.period_end - timedelta(days=1)).isoformat()}"
        expected = _feedback_period(feedback, label, comparing=False, trend=capability.max_periods is not None)
        if expected != final_window:
            return False
    # low_ratio (UC03).
    if capability.allows_low_ratio:
        try:
            ratio = explicit_low_ratio(normalized)
        except ValueError:
            return False
        if ratio is not None and Decimal(str(ratio)) != Decimal(str(filters.low_ratio)):
            return False
    numbers = {match["number"].replace(",", ".") for match in _THRESHOLD_VALUE.finditer(normalized)}
    # Ranking: top N / N chiến dịch và từ hướng.
    if final.ranking is not None:
        limits = RANK_LIMIT.findall(normalized)
        if len(limits) > 1 or (limits and int(limits[0]) != final.ranking.limit):
            return False
        if final.ranking.limit != baseline.ranking.limit and str(final.ranking.limit) not in numbers:
            return False
        if not _agrees(_direction_signals(numbers_text), final.ranking.direction):
            return False
    # Threshold: từ toán tử và giá trị.
    if final.threshold is not None:
        if not _agrees(_operator_signals(numbers_text, baseline.threshold.operator), final.threshold.operator):
            return False
        stated = extract_threshold(normalized, final.metrics[0])
        if stated is not None and stated.value != final.threshold.value:
            return False
        if final.threshold.value != baseline.threshold.value:
            candidates = {
                _threshold_value(match[0], final.threshold.unit)
                for match in _THRESHOLD_VALUE.finditer(normalized)
            }
            if final.threshold.value not in candidates:
                return False
    # Metric: mã metric nêu trong góp ý phải nằm trong metric cuối.
    folded = kept.casefold()
    mentioned = {metric for metric in METRIC_REGISTRY if re.search(rf"(?<!\w){metric}(?!\w)", folded)}
    if not mentioned <= set(final.metrics):
        return False
    # Kênh: phạm vi kênh đọc được bằng code phải khớp channels / exclude_channels cuối.
    raw_names = {channel.casefold() for channel in [*(filters.channels or []), *(filters.exclude_channels or [])]}
    final_channels = {canonical_channel(channel) for channel in filters.channels or []}
    final_excluded = {canonical_channel(channel) for channel in filters.exclude_channels or []}
    scope = read_channel_scope(kept, frozenset(raw_names | set(CHANNEL_ALIASES)))
    if scope is not None:
        include, exclude = ({canonical_channel(name) for name in names} for names in scope)
        if (include and include != final_channels) or not exclude <= final_excluded:
            return False
    # Mọi kênh (kể cả alias) nhắc trong góp ý phải có trong channels / exclude_channels cuối. Chặn ca
    # "top 4 ben Email": không có từ khóa phạm vi nên read_channel_scope bỏ qua, LLM bỏ luôn Email vẫn lọt.
    # Bỏ qua mệnh đề gỡ / xóa loại trừ (kênh biến mất là đúng) và phần trước "sang / thành" (giá trị cũ).
    named = re.compile(rf"(?<!\w){channel_names_pattern(set(EXCLUSION_CHANNELS) | set(CHANNEL_ALIASES))}")
    for clause in _EDIT_CLAUSE_SPLIT.split(kept.casefold()):
        if _channel_actions(clause) & {"remove", "clear"}:
            continue
        if any(
            canonical_channel(name) not in final_channels | final_excluded
            for name in named.findall(_after_last_connector(clause))
        ):
            return False
    return True


def _apply_changes(content: str, feedback: str, baseline: PlannerAnalysis, *, comparing: bool) -> PlannerAnalysis:
    result = _RevisionResponse.model_validate_json(content)
    if (result.status == "ready") != (result.changes is not None):
        raise ValueError("revision_changes_require_ready")
    if result.changes is None:
        return (
            _clarification()
            if result.status == "needs_clarification"
            else PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
        )

    changes = result.changes
    if not changes.model_dump(exclude_none=True):
        raise ValueError("empty_revision_changes")
    # metric và limit / value của ranking, threshold phải là đoạn chép nguyên văn từ góp ý.
    # Kỳ và low_ratio được grounding theo giá trị chuẩn hóa (bên dưới), không theo chuỗi nguyên văn.
    copied = (changes.metric, changes.ranking and changes.ranking.limit, changes.threshold and changes.threshold.value)
    for value in (value for value in copied if value is not None):
        if not value.strip() or not re.search(rf"(?<!\w){re.escape(value)}(?!\w)", feedback):
            raise ValueError("ungrounded_revision_value")
    for channel in changes.channels or []:
        if not channel.strip() or not _channel_in_feedback(channel, feedback):
            raise ValueError("ungrounded_revision_value")
    if changes.channels and len({channel.casefold() for channel in changes.channels}) != len(changes.channels):
        raise ValueError("duplicate_revision_channels")
    capability = CAPABILITY_REGISTRY[baseline.intent]
    if (
        (not capability.allows_low_ratio and changes.low_ratio is not None)
        or (not comparing and changes.compare_period is not None)
        or (not comparing and changes.metric is not None)  # #85: chỉ compare được đổi metric
        or (changes.ranking is not None and baseline.ranking is None)
        or (changes.threshold is not None and baseline.threshold is None)
    ):
        return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
    clauses = [text.strip(" .?!") for text in _EDIT_CLAUSE_SPLIT.split(feedback.casefold())]
    if not _channel_edits_match(clauses, changes) or not _metric_edit_matches(clauses, changes):
        return _clarification()

    filters = baseline.filters.model_dump()
    if changes.channels is not None:
        # Giống exclude_channels: "chỉ lấy gg" phải lọc "google", không lọc chuỗi "gg".
        filters["channels"] = [catalog_channel(channel) for channel in changes.channels]
    exclusion = changes.exclude_channels
    if exclusion is not None:
        for channel in exclusion.channels or []:
            if not _channel_in_feedback(channel, feedback):
                raise ValueError("ungrounded_revision_value")
        # Danh sách loại chỉ có nghĩa với tên trong catalog: "fb" / "Meta" → "facebook".
        requested = normalize_channels([catalog_channel(channel) for channel in exclusion.channels or []]) or []
        current = normalize_channels(filters["exclude_channels"]) or []
        if exclusion.action == "add":
            excluded = normalize_channels(current + requested)
        elif exclusion.action == "remove":
            removed = {channel.casefold() for channel in requested}
            excluded = [channel for channel in current if channel.casefold() not in removed]
        else:
            excluded = requested
        if issue := channel_filter_issue(None, requested):
            return issue
        filters["exclude_channels"] = excluded or None
    if issue := channel_filter_issue(normalize_channels(filters["channels"]), filters["exclude_channels"]):
        return issue
    chosen = []
    for value, prefix, role in ((changes.period, "period", "target"), (changes.compare_period, "compare", "base")):
        if value is None:
            continue
        window = _feedback_period(
            feedback, value, comparing=comparing, trend=capability.max_periods is not None, role=role
        )
        if window is None or window in chosen:  # thiếu kỳ, mơ hồ, hoặc 2 vai trò cùng 1 kỳ
            return _clarification()
        chosen.append(window)
        filters[f"{prefix}_start"], filters[f"{prefix}_end"] = window
    if changes.low_ratio is not None:
        filters["low_ratio"] = _feedback_low_ratio(feedback, changes.low_ratio)
        if filters["low_ratio"] is None:
            return _clarification()
    metrics = baseline.metrics
    if changes.metric is not None:
        metric = changes.metric.casefold()
        if metric not in METRIC_REGISTRY:
            return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
        # Ngưỡng giữ nguyên đơn vị: đổi giữa metric VND và metric tỷ lệ thì ngưỡng cũ vô nghĩa.
        unit = "ratio" if METRIC_REGISTRY[metric].inputs else "VND"
        if baseline.threshold is not None and baseline.threshold.unit != unit:
            return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
        metrics = [metric]
    parameters: dict[str, Any] = {}
    if changes.ranking is not None:
        parameters["ranking"] = _revised_ranking(changes.ranking, feedback, baseline.ranking)
    if changes.threshold is not None:
        parameters["threshold"] = _revised_threshold(changes.threshold, feedback, baseline.threshold)
    if None in parameters.values():
        return _clarification()
    try:
        revised_filters = AnalysisFilters.model_validate(filters)
    except ValidationError:
        raise ValueError("invalid_revision_filters") from None
    final = _merge_revision(baseline, revised_filters, metrics, **parameters)
    if final.status != PlannerStatus.READY:
        return final
    # Guard cuối (đường LLM): LLM bỏ sót việc nào trong góp ý thì không được ra READY.
    known = {
        channel.casefold()
        for channel in [*(revised_filters.channels or []), *(revised_filters.exclude_channels or []),
                        *(baseline.filters.channels or []), *(baseline.filters.exclude_channels or [])]
    }
    if _unknown_channel(feedback, known):
        return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
    if not _feedback_signals_agree(feedback, baseline, final):
        return _clarification()
    return final


def _merge_revision(
    baseline: PlannerAnalysis, revised_filters: AnalysisFilters, metrics: list[str], **parameters: Any
) -> PlannerAnalysis:
    """Apply revised filters, metrics and capability parameters on top of ``baseline``.

    Enrichment, Not Replacement: shared by the LLM path and every fast path so all
    run the same checks.

    Args:
        baseline: Analysis rebuilt from the current plan.
        revised_filters: Filters after the edit.
        metrics: Metrics after the edit.
        **parameters: Changed capability parameters, e.g. ``ranking=...`` or ``threshold=...``.

    Returns:
        ``needs_clarification`` when nothing changed or a trend range no longer forms
        3–12 buckets; otherwise a copy of ``baseline`` where fields not edited
        (ranking, threshold, scope) stay untouched.
    """
    if (
        revised_filters == baseline.filters
        and metrics == baseline.metrics
        and all(getattr(baseline, name) == value for name, value in parameters.items())
    ):
        return _clarification()
    capability = CAPABILITY_REGISTRY[baseline.intent]
    domains = set().union(*(METRIC_REGISTRY[metric].domains for metric in metrics))
    update = {"domains": sorted(domains), "metrics": metrics, "filters": revised_filters, **parameters}
    if capability.max_periods is not None:
        trend_periods = _trend_periods(capability, revised_filters)
        if trend_periods is None:
            return _clarification()
        update["trend_periods"] = trend_periods
    # Delta update: ranking / ngưỡng / scope không có trong góp ý thì giữ nguyên từ baseline.
    return baseline.model_copy(update=update)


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
    if not _only_filler(_FAST_PERIOD_FILLER, PERIOD_TOKEN.sub(" ", feedback)):
        return None
    # 1 token kỳ, hoặc 2 token dạng khoảng "X đến / tới Y". "từ X sang / thành Y" là đổi cũ → mới: để LLM.
    tokens = list(PERIOD_TOKEN.finditer(feedback))
    if len(tokens) > 2 or (
        len(tokens) == 2 and not re.fullmatch(r"\s*(?:đến|tới)\s*", feedback[tokens[0].end():tokens[1].start()])
    ):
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
    return _with_filters(baseline, period_start=target[0], period_end=target[1])


def _exclusion_fast_path(feedback: str, baseline: PlannerAnalysis) -> PlannerAnalysis | None:
    """Add channels to ``exclude_channels`` in code when ``feedback`` only excludes channels.

    Same as an LLM ``exclude_channels`` change with action ``add``. Returns None (caller
    falls back to the LLM) unless the feedback has exactly one exclude scope, no include
    scope, and only exclusion filler around the channel names.
    """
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


_FAST_PATHS = (
    ("period", _period_fast_path),
    ("exclude_channels", _exclusion_fast_path),
    ("low_ratio", _low_ratio_fast_path),
    ("ranking", _ranking_fast_path),
    ("threshold", _threshold_fast_path),
)


async def _llm_revision(
    ticket: PlannerTicket, feedback: str, baseline: PlannerAnalysis, llm: Runnable | None, *, comparing: bool
) -> PlannerAnalysis:
    """Ask the LLM for the requested changes and apply them on top of ``baseline``."""
    prompt = (
        load_prompt("plan_revision.md")
        .replace("{{metrics}}", ", ".join(METRIC_REGISTRY))
        .replace("{{schema}}", _REVISION_SCHEMA)
    )
    messages = [
        SystemMessage(content=prompt),
        HumanMessage(
            content=json.dumps(
                {
                    "original_ticket": ticket.model_dump(mode="json"),
                    # Ẩn tham số capability: LLM thấy field nào thường trả lại field đó → extra_forbidden.
                    # Các field này vẫn được giữ qua baseline.model_copy trong _merge_revision.
                    "current_analysis": baseline.model_dump(
                        mode="json", exclude={"ranking", "threshold", "metric_scope", "trend_periods"}
                    ),
                    "analyst_feedback": feedback,
                },
                ensure_ascii=False,
            )
        ),
    ]
    try:
        analysis, _, _ = await run_classifier(
            messages, llm, lambda content: _apply_changes(content, feedback, baseline, comparing=comparing)
        )
    except PlannerError as exc:
        # Output sai sau retry (ungrounded_revision_value, extra_forbidden...) là lỗi nghiệp vụ:
        # hỏi lại kèm chip mẫu (422) thay vì 502. Lỗi provider_* vẫn raise như cũ.
        if str(exc) != "invalid_planner_output":
            raise
        logger.warning(
            "plan_revision_invalid_output attempts=%d validation_errors=%s",
            exc.attempts,
            ",".join(exc.validation_errors),
        )
        return _clarification()
    return analysis


async def revise_query_plan(
    ticket: PlannerTicket,
    current_plan: QueryPlan,
    feedback: str,
    *,
    revision: int,
    validator: QueryValidator,
    max_rows_scanned: int,
    selector: TemplateSelector | None = None,
    llm: Runnable | None = None,
) -> PlanBuildResult:
    """Build the workflow's next revision with fresh SQL validation and bound cost estimates.

    Business outcomes use PlanBuildResult. LLM output that is still invalid after the
    retry also becomes ``needs_clarification``. Invalid workflow revision, provider
    failures, and guard or template failures propagate as in the initial planning path.
    """
    if type(revision) is not int or revision != current_plan.revision + 1:
        raise PlanBuildError("invalid_revision")
    # Fast path / guard đọc góp ý bằng regex: góp ý NFD (dấu rời) phải về NFC trước, như câu hỏi ở Planner.
    feedback = unicodedata.normalize("NFC", feedback)
    operations = {op.op: op for op in current_plan.operations}
    intents = [intent for intent, definition in CAPABILITY_REGISTRY.items() if definition.operation in operations]
    if (
        len(intents) != 1
        or current_plan.params.currency != "VND"
        or any(query.kind != QueryKind.TEMPLATE for query in current_plan.queries)
    ):
        analysis = PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
    elif not feedback.strip():
        analysis = _clarification()
    else:
        intent = intents[0]
        capability = CAPABILITY_REGISTRY[intent]
        comparing = capability.periods == 2
        guardrails.log_injection_markers(feedback, source="plan_revision")  # chỉ log, không chặn
        baseline = _baseline_analysis(
            intent, operations[OperationType(capability.operation)].args, current_plan
        )
        # Cùng luật với Planner: kênh chưa có dữ liệu ("Chỉ lấy Zalo") → unsupported kèm lý do,
        # "tt" đứng riêng → hỏi lại. Kiểm trước fast path / LLM để không map Zalo / tt sang kênh khác.
        wording_issue = channel_wording_issue(feedback)
        # Đường tắt: góp ý chỉ làm đúng 1 việc (đổi kỳ / loại kênh / đổi ngưỡng) → xử lý bằng code.
        # Không khớp loại nào, hoặc khớp nhiều loại cùng lúc → gọi LLM như cũ.
        # Dấu câu cuối ("Ngưỡng 80%.") không phải chữ thừa: bỏ trước khi kiểm chữ đệm.
        plain = feedback.strip().rstrip(" .?!")
        matches = (
            [(kind, result) for kind, path in _FAST_PATHS if (result := path(plain, baseline)) is not None]
            if wording_issue is None else []
        )
        if wording_issue is not None:
            analysis = wording_issue
        elif len(matches) == 1:
            kind, analysis = matches[0]
            logger.info(
                "plan_revision_fast_path intent=%s status=%s kind=%s", intent.value, analysis.status.value, kind
            )
        else:
            analysis = await _llm_revision(ticket, feedback, baseline, llm, comparing=comparing)
    # Giới hạn #12 ở Gate 1 revise: kỳ mới (chính lẫn đối chiếu, mọi intent, fast path lẫn LLM) có tháng ngoài
    # dữ liệu seed → hỏi lại như Planner, không dựng plan chạy ra bảng rỗng.
    if analysis.status == PlannerStatus.READY and analysis.filters is not None:
        filters = analysis.filters
        windows = [
            (start, end)
            for start, end in ((filters.period_start, filters.period_end), (filters.compare_start, filters.compare_end))
            if start is not None and end is not None
        ]
        if coverage_issue := period_coverage_issue(analysis.domains, windows):
            analysis = coverage_issue
    return build_query_plan(
        analysis, validator=validator, max_rows_scanned=max_rows_scanned, revision=revision, selector=selector
    )
