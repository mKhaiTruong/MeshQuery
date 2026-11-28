"""Analyze a Ticket before SQL template selection."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from time import perf_counter
from typing import Literal, Self, TypeVar

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from openai import APIConnectionError, APIStatusError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.agents.guardrails import guardrails
from src.agents.prompts import load_prompt
from src.agents.query_registry import (
    DOMAIN_REGISTRY,
    EXCLUSION_CHANNELS,
    INTENT_REGISTRY,
    METRIC_REGISTRY,
    Domain,
    PlannerIntent,
    normalize_channels,
)
from src.models.schemas import PlannerStatus
from src.services.llm import get_llm, llm_budget

Grain = Literal["week", "month"]
Period = tuple[date, date]
_DATE_TOKEN = r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})"
_PERIOD_TOKEN = re.compile(
    rf"(?P<date_range>\b{_DATE_TOKEN}\s*(?:đến|tới|to|[-–—])\s*{_DATE_TOKEN}\b)"
    rf"|(?P<single_date>\b{_DATE_TOKEN}\b)"
    r"|\b(?P<iso_year>[0-9]{4})-(?P<iso_period>W[0-9]{2}|0[1-9]|1[0-2])\b"
    r"|\b(?P<kind>tháng|tuần|quý)\s+(?P<number>[0-9]{1,2})\b"
    r"(?:\s*(?:/|năm\s+|\s+)\s*(?P<year>[0-9]{4})\b)?",
    re.IGNORECASE,
)
_HINT_TOKEN = re.compile(r"([0-9]{4})-(W[0-9]{2}|0[1-9]|1[0-2])", re.IGNORECASE)
_PERIOD_ROLE = r"(?P<role>kỳ\s+(?:gốc|đối\s+chiếu|chính|mục\s+tiêu)|base|target)"
_PERIOD_ROLE_PREFIX = re.compile(rf"\b{_PERIOD_ROLE}\s*(?:(?:là|:|=)\s*)?(?:từ\s+)?$", re.IGNORECASE)
_PERIOD_ROLE_SUFFIX = re.compile(rf"^\s+(?:làm|là)\s+{_PERIOD_ROLE}\b", re.IGNORECASE)
_PERIOD_CLARIFICATION = re.compile(
    r"\b(?:kỳ(?:\s+chính)?|tháng(?:\s+và\s+năm)?|năm|khoảng\s+thời\s+gian)\b", re.IGNORECASE
)
_OTHER_CLARIFICATION = re.compile(
    r"\b(?:ngưỡng|kênh|chiến\s+dịch|campaign|metric|chỉ\s+số|roas|đối\s+chiếu|so\s+sánh|grain|mâu\s+thuẫn)\b",
    re.IGNORECASE,
)
_RATIO_TOKEN = re.compile(
    r"\b(?:low_ratio|ngưỡng|reconciled\s+roas)"
    r"\s*(?:thấp\s+hơn|dưới|bằng|là|[:=<])?\s*(\d+(?:[.,]\d+)?)\s*(%)?",
    re.IGNORECASE,
)
_EXCLUSION_PREFIX = r"ngoại\s+trừ|không\s+(?:tính|lấy)|bỏ(?:\s+qua)?|loại(?:\s+trừ)?|trừ|excluding|except"
_INCLUSION_PREFIX = r"chỉ(?:\s+lấy|\s+tính|\s+dùng)?|riêng|trên|theo\s+kênh|cho|only"
_CHANNEL_SCOPE = re.compile(
    rf"\b(?:(?P<exclude>{_EXCLUSION_PREFIX})|(?P<include>{_INCLUSION_PREFIX}))"
    r"\s+(?P<label>(?:các\s+)?(?:kênh|channels?)\s+)?",
    re.IGNORECASE,
)
_SHARED_MONTH_YEAR = re.compile(r"\s+và\s+tháng\s+\d{1,2}(?:/|\s+năm\s+|\s+)(\d{4})\b", re.IGNORECASE)
_CHANNEL_LIST_SEPARATOR = re.compile(r"\s*(?:,\s*(?:(?:và|and)\s+)?|\b(?:và|and)\s+)")
_UNCERTAIN_SCOPE = re.compile(r"\b(?:không\s+(?:phải\s+)?chỉ|không\s+(?:cần\s+)?loại|not\s+only)\b")
_ROAS_GAP_LABEL = re.compile(r"(?:(?:phân\s+tích|đối\s+soát|kiểm\s+tra)\s+)?roas\s+gap", re.IGNORECASE)


class PlannerTicket(BaseModel):
    """Fields from TicketCreate used by the Planner."""

    question: str = Field(min_length=1, max_length=2000, pattern=r"\S")
    grain: Grain | None = None
    period_hint: str | None = None


class AnalysisFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    grain: Grain | None = None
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


class PlannerAnalysis(BaseModel):
    """Internal B03 input when ready, or a business outcome for the Ticket."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: PlannerStatus
    intent: PlannerIntent | None = None
    domains: list[Domain] = Field(default_factory=list)
    metrics: list[str] = Field(default_factory=list)
    filters: AnalysisFilters | None = None
    suggestions: list[str] = Field(default_factory=list)


def channel_filter_issue(channels: list[str] | None, excluded: list[str] | None) -> PlannerAnalysis | None:
    excluded_keys = set(excluded or [])
    if excluded_keys - EXCLUSION_CHANNELS:
        return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
    if {channel.casefold() for channel in channels or []} & excluded_keys:
        return PlannerAnalysis(
            status=PlannerStatus.NEEDS_CLARIFICATION,
            suggestions=["Xác nhận kênh nào cần lấy và kênh nào cần loại trừ. Hai danh sách phải tách biệt."],
        )
    return None


def channel_names_pattern(names: set[str]) -> str:
    return r"(?:" + "|".join(re.escape(name) for name in sorted(names, key=lambda name: (-len(name), name))) + r")(?!\w)"


def _validate_channel_scope(question: str, channels: list[str] | None, excluded: list[str] | None) -> bool:
    """Check both polarities against explicit, bounded channel clauses."""
    question = question.casefold()
    if _UNCERTAIN_SCOPE.search(question):
        return False
    included_keys = {name.casefold() for name in channels or []}
    excluded_keys = set(excluded or [])
    names = re.compile(channel_names_pattern(set(EXCLUSION_CHANNELS) | included_keys))
    expected = {"include": set(), "exclude": set()}
    scopes = list(_CHANNEL_SCOPE.finditer(question))
    for index, scope in enumerate(scopes):
        polarity = "exclude" if scope["exclude"] else "include"
        end = scopes[index + 1].start() if index + 1 < len(scopes) else len(question)
        clause = question[scope.end():end]
        first = names.match(clause)
        if first is None:
            # General words such as "cho" also introduce non-channel clauses.
            if polarity == "exclude" or scope["label"] or scope["include"].startswith(("chỉ", "riêng", "only")):
                return False
            continue
        clause_channels = {first[0]}
        position = first.end()
        while separator := _CHANNEL_LIST_SEPARATOR.match(clause, position):
            following = names.match(clause, separator.end())
            if following is None:
                if clause[separator.end():].strip(" ,.;?!"):
                    return False
                break
            clause_channels.add(following[0])
            position = following.end()
        if re.match(r"\s+(?:hoặc|or)\b", clause[position:]):
            return False
        if expected[polarity] and expected[polarity] != clause_channels:
            return False
        expected[polarity] = clause_channels
    mentioned = set(re.findall(rf"(?<!\w){channel_names_pattern(set(EXCLUSION_CHANNELS))}", question))
    return (
        expected["include"] == included_keys
        and expected["exclude"] == excluded_keys
        and mentioned <= included_keys | excluded_keys
    )


def _explicit_roas_gap(ticket: PlannerTicket) -> PlannerAnalysis | None:
    """Recover a classifier abstention only for an entirely recognized UC03 request."""
    question = ticket.question.casefold().strip(" ,.;?!")
    scope = _CHANNEL_SCOPE.search(question)
    intent_text = question[:scope.start()] if scope else question
    periods = list(_PERIOD_TOKEN.finditer(intent_text))
    if len(periods) != 1:
        return None
    period = periods[0]
    # A recognized label and one period must account for the entire prefix.
    before = intent_text[:period.start()].strip(" ,;")
    after = intent_text[period.end():].strip(" ,;")
    if (before and after) or not _ROAS_GAP_LABEL.fullmatch(before or after):
        return None
    try:
        target, _ = _resolve_periods(ticket, comparing=False)
    except (ValueError, OverflowError):
        return None
    if target is None:
        return None

    filters = AnalysisFilters()
    if scope:
        name = channel_names_pattern(set(EXCLUSION_CHANNELS))
        remainder = question[scope.end():]
        if not re.fullmatch(rf"{name}(?:\s*(?:,\s*(?:(?:và|and)\s+)?|(?:và|and)\s+){name})*", remainder):
            return None
        names = normalize_channels(re.findall(rf"(?<!\w){name}", remainder))
        if scope["include"]:
            filters.channels = names
        else:
            filters.exclude_channels = names
    return PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=PlannerIntent.ROAS_GAP,
        domains=[Domain.MARKETING, Domain.SALES],
        metrics=["reported_roas", "reconciled_roas"],
        filters=filters,
    )


@dataclass(frozen=True)
class PlannerRun:
    analysis: PlannerAnalysis
    attempts: int
    validation_errors: tuple[str, ...]


class PlannerError(RuntimeError):
    """Sanitized technical failure for the caller's HTTP 500 handling."""

    def __init__(self, reason: str, attempts: int, validation_errors: tuple[str, ...] = ()):
        super().__init__(reason)
        self.attempts = attempts
        self.validation_errors = validation_errors


def _prompt() -> str:
    catalog = {
        "domains": sorted(DOMAIN_REGISTRY),
        "intents": sorted(INTENT_REGISTRY),
        "metrics": {name: sorted(metric.domains) for name, metric in METRIC_REGISTRY.items()},
        "exclusion_channel_ids": sorted(EXCLUSION_CHANNELS),
    }
    return (
        load_prompt("planner.md")
        .replace("{{catalog}}", json.dumps(catalog))
        .replace("{{schema}}", json.dumps(PlannerAnalysis.model_json_schema()))
    )


def _calendar_window(year: int, kind: str, number: int) -> Period:
    if kind == "tuần":
        start = date.fromisocalendar(year, number, 1)
        return start, start + timedelta(days=7)
    if kind == "quý":
        if not 1 <= number <= 4:
            raise ValueError("invalid_quarter")
        month, length = (number - 1) * 3 + 1, 3
    else:
        month, length = number, 1
    start = date(year, month, 1)
    next_year, next_month = divmod(month - 1 + length, 12)
    return start, date(year + next_year, next_month + 1, 1)


def _iso_window(year: str, period: str) -> Period:
    period = period.upper()
    kind = "tuần" if period.startswith("W") else "tháng"
    return _calendar_window(int(year), kind, int(period.removeprefix("W")))


def _parse_date(token: str) -> date:
    if "/" in token:
        day, month, year = map(int, token.split("/"))
        return date(year, month, day)
    return date.fromisoformat(token)


def _explicit_period_roles(question: str, match: re.Match[str]) -> set[str]:
    prefix = _PERIOD_ROLE_PREFIX.search(question[: match.start()])
    suffix = _PERIOD_ROLE_SUFFIX.match(question[match.end() :])
    target_labels = {"kỳ chính", "kỳ mục tiêu", "target"}
    labels = (" ".join(label["role"].casefold().split()) for label in (prefix, suffix) if label)
    return {"target" if label in target_labels else "base" for label in labels}


def _ticket_periods(
    ticket: PlannerTicket, comparing: bool
) -> tuple[list[Period], list[tuple[str, int]], Period | None, dict[str, Period]]:
    periods: list[Period] = []
    date_ranges: list[Period] = []
    partial: list[tuple[str, int]] = []
    roles: dict[str, Period] = {}
    hint_match = _HINT_TOKEN.fullmatch(ticket.period_hint or "")
    if ticket.period_hint and hint_match is None:
        raise ValueError("invalid_period_hint")
    hint = _iso_window(*hint_match.groups()) if hint_match else None
    for match in _PERIOD_TOKEN.finditer(ticket.question):
        if match["date_range"]:
            start, last_day = map(_parse_date, re.findall(_DATE_TOKEN, match["date_range"]))
            if start > last_day:
                raise ValueError("reversed_date_range")
            window = (start, last_day + timedelta(days=1))
            date_ranges.append(window)
        elif match["single_date"]:
            day = _parse_date(match["single_date"])
            window = (day, day + timedelta(days=1))
            periods.append(window)
        elif match["iso_year"]:
            window = _iso_window(match["iso_year"], match["iso_period"])
            periods.append(window)
        else:
            kind, number = match["kind"].casefold(), int(match["number"])
            year = match["year"]
            if not year and comparing and kind == "tháng":
                shared_year = _SHARED_MONTH_YEAR.match(ticket.question, match.end())
                if shared_year:
                    year = shared_year[1]
            if year:
                window = _calendar_window(int(year), kind, number)
            elif (
                hint_match is not None
                and hint is not None
                and kind == ("tuần" if hint_match[2].upper().startswith("W") else "tháng")
                and number == int(hint_match[2].upper().removeprefix("W"))
            ):
                window = hint
            else:
                partial.append((kind, number))
                continue
            periods.append(window)
        if comparing:
            for role in _explicit_period_roles(ticket.question, match):
                if role in roles and roles[role] != window:
                    raise ValueError("conflicting_comparison_roles")
                roles[role] = window
    if not comparing and date_ranges:
        periods = [
            period
            for period in periods
            if not any(period[0] <= start and end <= period[1] for start, end in date_ranges)
        ]
    return list(dict.fromkeys([*periods, *date_ranges])), partial, hint, roles


def _resolve_periods(ticket: PlannerTicket, comparing: bool) -> tuple[Period | None, Period | None]:
    windows, partial, hint, roles = _ticket_periods(ticket, comparing)
    if not comparing:
        if partial:
            if hint is not None:
                raise ValueError("conflicting_period_hint")
            return None, None
        if not windows:
            return hint, None
        windows.sort()
        if any(previous[1] != current[0] for previous, current in zip(windows, windows[1:])):
            raise ValueError("non_contiguous_periods")
        target = (windows[0][0], windows[-1][1])
        if hint is not None and hint != target:
            raise ValueError("conflicting_period_hint")
        return target, None

    if len(windows) > 2 or partial:
        raise ValueError("ambiguous_comparison_periods")

    target = roles.get("target")
    base = roles.get("base")
    if target is not None and target == base:
        raise ValueError("conflicting_comparison_roles")
    if len(windows) == 2:
        if target is None and base is None:
            if windows[0][0] == windows[1][0]:
                raise ValueError("ambiguous_comparison_periods")
            base, target = sorted(windows)
        elif target is None:
            target = next(window for window in windows if window != base)
        elif base is None:
            base = next(window for window in windows if window != target)
        if hint is not None and hint != target:
            raise ValueError("conflicting_period_hint")
        return target, base

    if windows and base is None:
        target = windows[0]
    if hint is not None:
        if (target is not None and target != hint) or base == hint:
            raise ValueError("conflicting_period_hint")
        target = hint
    return target, base


def _explicit_low_ratio(question: str) -> float | None:
    ratios = set()
    for number, percent in _RATIO_TOKEN.findall(question):
        value = Decimal(number.replace(",", "."))
        if percent:
            value /= 100
        ratios.add(value)
    if not ratios:
        return None
    if len(ratios) != 1:
        raise ValueError("conflicting_low_ratio")
    ratio = ratios.pop()
    if not 0 < ratio <= 1:
        raise ValueError("invalid_low_ratio")
    return float(ratio)


def _validate_analysis(result: PlannerAnalysis, ticket: PlannerTicket) -> PlannerAnalysis:
    domains = set(result.domains)
    if len(result.domains) != len(domains):
        raise ValueError("duplicate_domains")

    if len(result.metrics) != len(set(result.metrics)):
        raise ValueError("duplicate_metrics")
    for name in result.metrics:
        metric = METRIC_REGISTRY.get(name)
        if metric is None:
            raise ValueError("unknown_metric")
        if not metric.domains.issubset(domains):
            raise ValueError("missing_metric_domains")

    if result.status == PlannerStatus.UNSUPPORTED:
        if result.intent is not None or result.domains or result.metrics or result.filters is not None:
            raise ValueError("unsupported_has_analysis")
    if result.status == PlannerStatus.NEEDS_CLARIFICATION:
        if not any(suggestion.strip() for suggestion in result.suggestions):
            raise ValueError("clarification_requires_suggestions")
    elif result.suggestions:
        raise ValueError("unexpected_suggestions")

    if result.status != PlannerStatus.READY:
        explicit_gap = _explicit_roas_gap(ticket)
        if explicit_gap is not None:
            result = explicit_gap

    filters = result.filters or AnalysisFilters()
    channels = normalize_channels(filters.channels)
    excluded = normalize_channels(filters.exclude_channels)
    for channel in [*(channels or []), *(excluded or [])]:
        if not re.search(rf"(?<!\w){re.escape(channel.casefold())}(?!\w)", ticket.question.casefold()):
            raise ValueError("unmentioned_channel")
    channel_issue = channel_filter_issue(channels, excluded)
    if channel_issue:
        return channel_issue
    if filters.low_ratio is not None and result.intent != PlannerIntent.ROAS_GAP:
        raise ValueError("low_ratio_requires_uc03")
    comparing = result.intent == PlannerIntent.COMPARE_PERIOD
    if not comparing and (filters.compare_start is not None or filters.compare_end is not None):
        raise ValueError("comparison_dates_require_compare_period")

    recover_period = (
        result.status == PlannerStatus.NEEDS_CLARIFICATION
        and result.intent == PlannerIntent.ROAS_GAP
        and set(result.metrics) == {"reported_roas", "reconciled_roas"}
        and all(
            _PERIOD_CLARIFICATION.search(suggestion) and not _OTHER_CLARIFICATION.search(suggestion)
            for suggestion in result.suggestions
            if suggestion.strip()
        )
    )
    if result.status != PlannerStatus.READY and not recover_period:
        return result
    if not _validate_channel_scope(ticket.question, channels, excluded):
        return PlannerAnalysis(
            status=PlannerStatus.NEEDS_CLARIFICATION,
            suggestions=["Xác nhận danh sách kênh cần lấy và danh sách kênh cần loại trừ."],
        )
    if result.intent is None or not result.metrics:
        raise ValueError("ready_requires_intent_and_metrics")

    if result.intent == PlannerIntent.ROAS_GAP:
        required_metrics = {
            "reported_roas",
            "reconciled_roas",
        }

        if set(result.metrics) != required_metrics:
            raise ValueError("uc03_requires_both_roas_metrics")

    elif result.intent == PlannerIntent.COMPARE_PERIOD:
        if len(result.metrics) != 1:
            raise ValueError("compare_period_requires_one_metric")

    grain = ticket.grain or filters.grain or "month"
    suggestions = []
    low_ratio = None
    if result.intent == PlannerIntent.ROAS_GAP:
        try:
            low_ratio = _explicit_low_ratio(ticket.question)
        except ValueError:
            suggestions.append("Xác nhận một ngưỡng ROAS lớn hơn 0 và không vượt quá 100%.")
    try:
        target, base = _resolve_periods(ticket, comparing)
    except (ValueError, OverflowError) as exc:
        target = base = None
        if str(exc) == "conflicting_period_hint":
            suggestions.append("Xác nhận kỳ cần dùng vì kỳ trong câu hỏi và kỳ gợi ý không khớp.")
        else:
            suggestions.append("Xác nhận lại các mốc thời gian và năm cần phân tích.")
    else:
        if target is None:
            suggestions.append("Cung cấp kỳ chính, kèm năm.")
        if comparing and base is None:
            suggestions.append("Cung cấp kỳ đối chiếu, kèm năm.")

    period_start, period_end = target or (None, None)
    compare_start, compare_end = base or (None, None)
    resolved_filters = AnalysisFilters(
        grain=grain,
        period_start=period_start,
        period_end=period_end,
        compare_start=compare_start,
        compare_end=compare_end,
        channels=channels,
        exclude_channels=excluded,
        low_ratio=low_ratio,
    )
    return result.model_copy(
        update={
            "status": PlannerStatus.NEEDS_CLARIFICATION if suggestions else PlannerStatus.READY,
            "filters": resolved_filters,
            "suggestions": suggestions,
        }
    )


async def analyze_ticket(
    ticket: PlannerTicket,
    *,
    llm: Runnable | None = None,
    observe_response: Callable[[object, float], None] | None = None,
) -> PlannerRun:
    """Call the classify provider at most twice and validate its JSON.

    The optional observer receives each raw response and provider duration in seconds.
    """
    guardrails.log_injection_markers(ticket.question, source="planner")  # chỉ log, không chặn
    messages = [
        SystemMessage(content=_prompt()),
        HumanMessage(content=ticket.model_dump_json(exclude_none=True)),
    ]

    def decode(content: str) -> PlannerAnalysis:
        return _validate_analysis(PlannerAnalysis.model_validate_json(content), ticket)

    analysis, attempts, errors = await _run_classifier(messages, llm, decode, observe_response=observe_response)
    return PlannerRun(analysis, attempts, errors)


_Classification = TypeVar("_Classification")


async def _run_classifier(
    messages: list[SystemMessage | HumanMessage],
    llm: Runnable | None,
    decode: Callable[[str], _Classification],
    *,
    observe_response: Callable[[object, float], None] | None = None,
) -> tuple[_Classification, int, tuple[str, ...]]:
    # Chỉ LLM thật (tự tạo qua get_llm) mới tốn quota; stub / llm inject không đếm.
    metered = llm is None
    try:
        if llm is None:
            llm = get_llm("classify", max_retries=0).bind(response_format={"type": "json_object"})
    except Exception:
        raise PlannerError("provider_configuration_failed", attempts=0) from None

    errors: list[str] = []
    for attempt in (1, 2):
        if metered:
            llm_budget.consume()  # LLM10: hết lượt ngày → LLMBudgetExceededError (429), không gọi LLM
        started = perf_counter() if observe_response is not None else 0.0
        try:
            response = await llm.ainvoke(messages)  # Gửi message đến llm và đợi phản hồi
        except APIStatusError as exc:
            raise PlannerError(f"provider_http_{exc.status_code}", attempt, tuple(errors)) from None
        except APIConnectionError:
            raise PlannerError("provider_connection_failed", attempt, tuple(errors)) from None
        except Exception:
            raise PlannerError("provider_request_failed", attempt, tuple(errors)) from None
        try:
            content = response.content  # kết quả
            if observe_response is not None:
                observe_response(content, perf_counter() - started)
            if not isinstance(content, str):
                raise ValueError("expected_json_text")
            return decode(content), attempt, tuple(errors)
        except ValidationError as exc:
            error = ",".join(sorted({item["type"] for item in exc.errors(include_input=False)}))
        except ValueError as exc:
            error = str(exc)
        errors.append(error)
        messages.append(SystemMessage(content=f"Phản hồi trước không hợp lệ ({error}). Trả lại JSON đúng schema."))
    raise PlannerError("invalid_planner_output", attempts=2, validation_errors=tuple(errors))
