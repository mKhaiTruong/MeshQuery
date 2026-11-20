"""Analyze a Ticket before SQL template selection."""

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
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


def _calendar_window(year: int, period: str) -> tuple[date, date]:
    if period.startswith("W"):
        start = date.fromisocalendar(year, int(period[1:]), 1)
        return start, start + timedelta(days=7)
    month = int(period)
    start = date(year, month, 1)
    end = date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)
    return start, end


def _calendar_windows(ticket: PlannerTicket) -> dict[date, date]:
    question = ticket.question
    # A custom date range can fall within a named calendar month.
    if re.search(r"\b(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})\b", question):
        return {}
    tokens = re.findall(r"\b([0-9]{4})-(W[0-9]{2}|0[1-9]|1[0-2])\b", question)
    tokens += [
        (year, month)
        for month, year in re.findall(r"\btháng\s+(0?[1-9]|1[0-2])\s*(?:/|năm\s+)\s*([0-9]{4})\b", question, re.I)
    ]
    if not tokens and ticket.period_hint:
        match = re.fullmatch(r"([0-9]{4})-(W[0-9]{2}|0[1-9]|1[0-2])", ticket.period_hint)
        if match:
            tokens.append(match.groups())
    windows = {}
    for year, period in tokens:
        try:
            start, end = _calendar_window(int(year), period)
        except (ValueError, OverflowError):
            continue
        windows[start] = end
    return windows


def _normalize_calendar_periods(
    filters: AnalysisFilters, windows: dict[date, date], comparing: bool
) -> AnalysisFilters:
    if not windows:
        return filters
    if not comparing and len(windows) == 1:
        start, end = next(iter(windows.items()))
        if filters.period_start is not None and filters.period_start != start:
            raise ValueError("period_does_not_match_ticket")
        return filters.model_copy(update={"period_start": start, "period_end": end})
    if filters.period_start in windows:
        filters = filters.model_copy(update={"period_end": windows[filters.period_start]})
    if filters.compare_start in windows:
        filters = filters.model_copy(update={"compare_end": windows[filters.compare_start]})
    return filters


def _validate_analysis(result: PlannerAnalysis, ticket: PlannerTicket) -> PlannerAnalysis:
    domains = set(result.domains)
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

    if result.status != PlannerStatus.READY:
        return result
    if result.intent is None or not result.metrics:
        raise ValueError("ready_requires_intent_and_metrics")
    if result.intent == PlannerIntent.ROAS_GAP and not {"reported_roas", "reconciled_roas"}.issubset(result.metrics):
        raise ValueError("uc03_requires_both_roas_metrics")

    calendar_starts = _calendar_windows(ticket)
    filters = _normalize_calendar_periods(filters, calendar_starts, comparing)
    periods = [(filters.period_start, filters.period_end)]
    if comparing:
        periods.append((filters.compare_start, filters.compare_end))
        if all(bound is not None for bound in periods[0]) and periods[0] == periods[1]:
            raise ValueError("comparison_requires_distinct_periods")
    known_years = set(re.findall(r"(?<!\d)[0-9]{4}(?!\d)", f"{ticket.question} {ticket.period_hint or ''}"))
    if any(
        start is None or end is None or (str(start.year) not in known_years and start not in calendar_starts)
        for start, end in periods
    ):
        return result.model_copy(
            update={
                "status": PlannerStatus.NEEDS_CLARIFICATION,
                "filters": AnalysisFilters(grain=filters.grain, channels=filters.channels, low_ratio=filters.low_ratio),
                "suggestions": [
                    "Cung cấp kỳ chính và kỳ đối chiếu, kèm năm." if comparing else "Cung cấp kỳ chính, kèm năm."
                ],
            }
        )

    return result.model_copy(
        update={"filters": filters.model_copy(update={"grain": filters.grain or ticket.grain or "month"})}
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
            response = await llm.ainvoke(messages)
        except APIStatusError as exc:
            raise PlannerError(f"provider_http_{exc.status_code}", attempt, tuple(errors)) from None
        except APIConnectionError:
            raise PlannerError("provider_connection_failed", attempt, tuple(errors)) from None
        except Exception:
            raise PlannerError("provider_request_failed", attempt, tuple(errors)) from None
        try:
            content = response.content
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
