"""Analyze a Ticket before SQL template selection."""

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal, Self

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from openai import APIConnectionError, APIStatusError
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.agents.prompts import load_prompt
from src.agents.query_registry import DOMAIN_REGISTRY, INTENT_REGISTRY, METRIC_REGISTRY, Domain, PlannerIntent
from src.models.schemas import PlannerStatus
from src.services.llm import get_llm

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
_BASE_PERIOD_PREFIX = re.compile(r"\bvới\s+(?:từ\s+)?$", re.IGNORECASE)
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


def _ticket_periods(
    ticket: PlannerTicket, comparing: bool
) -> tuple[list[Period], list[tuple[str, int]], Period | None, set[Period]]:
    periods: list[Period] = []
    date_ranges: list[Period] = []
    partial: list[tuple[str, int]] = []
    explicit_bases: set[Period] = set()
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
            if not match["year"]:
                partial.append((kind, number))
                continue
            window = _calendar_window(int(match["year"]), kind, number)
            periods.append(window)
        if comparing and _BASE_PERIOD_PREFIX.search(ticket.question[: match.start()]):
            explicit_bases.add(window)

    hint_match = _HINT_TOKEN.fullmatch(ticket.period_hint or "")
    if ticket.period_hint and hint_match is None:
        raise ValueError("invalid_period_hint")
    hint = _iso_window(*hint_match.groups()) if hint_match else None
    if hint_match and partial:
        year, token = hint_match.groups()
        for kind, number in partial[:]:
            if kind != ("tuần" if token.upper().startswith("W") else "tháng"):
                continue
            if _calendar_window(int(year), kind, number) == hint:
                partial.remove((kind, number))
    if not comparing and date_ranges:
        periods = [
            period
            for period in periods
            if not any(period[0] <= start and end <= period[1] for start, end in date_ranges)
        ]
    return list(dict.fromkeys([*periods, *date_ranges])), partial, hint, explicit_bases


def _resolve_periods(
    ticket: PlannerTicket, filters: AnalysisFilters, comparing: bool
) -> tuple[Period | None, Period | None]:
    windows, partial, hint, explicit_bases = _ticket_periods(ticket, comparing)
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

    if len(windows) > 2:
        raise ValueError("ambiguous_comparison_periods")

    target = next((window for window in windows if window[0] == filters.period_start), None)
    base = next((window for window in windows if window[0] == filters.compare_start), None)
    if len(windows) == 2:
        if len(explicit_bases) == 1:
            base = next(iter(explicit_bases))
            target = next(window for window in windows if window != base)
        if target is None or base is None or target == base or partial:
            raise ValueError("ambiguous_comparison_periods")
        if hint is not None and hint != target:
            raise ValueError("conflicting_period_hint")
        return target, base

    if windows:
        window = windows[0]
        target, base = (None, window) if window in explicit_bases else (window, None)
    if hint is not None:
        if target is not None and target != hint:
            raise ValueError("conflicting_period_hint")
        if not partial:
            target = hint
    if target == base:
        base = None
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

    filters = result.filters or AnalysisFilters()
    if filters.channels and any(
        not channel.strip() or channel.casefold() not in ticket.question.casefold() for channel in filters.channels
    ):
        raise ValueError("unmentioned_channel")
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
        target, base = _resolve_periods(ticket, filters, comparing)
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
        channels=filters.channels,
        low_ratio=low_ratio,
    )
    return result.model_copy(
        update={
            "status": PlannerStatus.NEEDS_CLARIFICATION if suggestions else PlannerStatus.READY,
            "filters": resolved_filters,
            "suggestions": suggestions,
        }
    )


async def analyze_ticket(ticket: PlannerTicket, *, llm: Runnable | None = None) -> PlannerRun:
    """Call the classify provider at most twice and validate its JSON."""
    try:
        if llm is None:
            llm = get_llm("classify", max_retries=0).bind(response_format={"type": "json_object"})
    except Exception:
        raise PlannerError("provider_configuration_failed", attempts=0) from None

    messages = [
        SystemMessage(content=_prompt()),
        HumanMessage(content=ticket.model_dump_json(exclude_none=True)),
    ]
    errors: list[str] = []
    for attempt in (1, 2):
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
            if not isinstance(content, str):
                raise ValueError("expected_json_text")
            result = PlannerAnalysis.model_validate_json(content)
            return PlannerRun(_validate_analysis(result, ticket), attempt, tuple(errors))
        except ValidationError as exc:
            error = ",".join(sorted({item["type"] for item in exc.errors(include_input=False)}))
        except ValueError as exc:
            error = str(exc)
        errors.append(error)
        messages.append(SystemMessage(content=f"Phản hồi trước không hợp lệ ({error}). Trả lại JSON đúng schema."))
    raise PlannerError("invalid_planner_output", attempts=2, validation_errors=tuple(errors))
