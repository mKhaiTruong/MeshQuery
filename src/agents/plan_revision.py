"""Apply a Data Analyst's requested changes before Gate 1 approval."""

import json
import re
from typing import Literal

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from src.agents.guardrails import guardrails
from src.agents.plan_builder import PlanBuildError, PlanBuildResult, QueryValidator, build_query_plan
from src.agents.planner import (
    _PERIOD_TOKEN,
    _RATIO_TOKEN,
    AnalysisFilters,
    PlannerAnalysis,
    PlannerTicket,
    _explicit_low_ratio,
    _run_classifier,
    _ticket_periods,
    channel_filter_issue,
)
from src.agents.prompts import load_prompt
from src.agents.query_registry import METRIC_REGISTRY, PlannerIntent, normalize_channels
from src.agents.template_selector import TemplateSelector
from src.models.schemas import OperationType, PlannerStatus, QueryKind, QueryPlan


class _ExclusionChange(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    action: Literal["add", "remove", "replace", "clear"]
    channels: list[str] | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def check_channels(self):
        if (self.action == "clear") != (self.channels is None):
            raise ValueError("invalid_exclusion_change")
        return self


class _RevisionChanges(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    channels: list[str] | None = Field(default=None, min_length=1)
    exclude_channels: _ExclusionChange | None = None
    period: str | None = None
    compare_period: str | None = None
    metric: str | None = None
    low_ratio: str | None = None


class _RevisionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["ready", "needs_clarification", "unsupported"]
    changes: _RevisionChanges | None = None


def _clarification() -> PlannerAnalysis:
    return PlannerAnalysis(
        status=PlannerStatus.NEEDS_CLARIFICATION,
        suggestions=[
            "Nêu rõ trường cần sửa và giá trị mới. Với kỳ phân tích, ghi rõ năm và kỳ chính hay kỳ đối chiếu."
        ],
    )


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
    values = changes.model_dump(exclude_none=True)
    if not values:
        raise ValueError("empty_revision_changes")
    for value in [*(changes.channels or []), *(v for v in values.values() if isinstance(v, str))]:
        if not value.strip() or not re.search(rf"(?<!\w){re.escape(value)}(?!\w)", feedback):
            raise ValueError("ungrounded_revision_value")
    if changes.channels and len({channel.casefold() for channel in changes.channels}) != len(changes.channels):
        raise ValueError("duplicate_revision_channels")
    if (comparing and changes.low_ratio is not None) or (
        not comparing and (changes.metric is not None or changes.compare_period is not None)
    ):
        return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)

    filters = baseline.filters.model_dump()
    if changes.channels is not None:
        filters["channels"] = changes.channels
    exclusion = changes.exclude_channels
    if exclusion is not None:
        requested = normalize_channels(exclusion.channels) or []
        for channel in requested:
            if not re.search(rf"(?<!\w){re.escape(channel.casefold())}(?!\w)", feedback.casefold()):
                raise ValueError("ungrounded_revision_value")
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
    for value, prefix in ((changes.period, "period"), (changes.compare_period, "compare")):
        if value is None:
            continue
        if not _PERIOD_TOKEN.fullmatch(value):
            return _clarification()
        try:
            windows, partial, _, _ = _ticket_periods(PlannerTicket(question=value), False)
        except (ValueError, OverflowError):
            return _clarification()
        if len(windows) != 1 or partial:
            return _clarification()
        filters[f"{prefix}_start"], filters[f"{prefix}_end"] = windows[0]
    if changes.low_ratio is not None:
        if not _RATIO_TOKEN.fullmatch(changes.low_ratio):
            return _clarification()
        try:
            filters["low_ratio"] = _explicit_low_ratio(changes.low_ratio)
        except ValueError:
            return _clarification()
        if filters["low_ratio"] is None:
            raise ValueError("invalid_revision_ratio")
    metrics = baseline.metrics
    if changes.metric is not None:
        metric = changes.metric.casefold()
        if metric not in METRIC_REGISTRY:
            return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
        metrics = [metric]
    try:
        revised_filters = AnalysisFilters.model_validate(filters)
    except ValidationError:
        raise ValueError("invalid_revision_filters") from None
    if revised_filters == baseline.filters and metrics == baseline.metrics:
        return _clarification()
    domains = set().union(*(METRIC_REGISTRY[metric].domains for metric in metrics))
    return PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=baseline.intent,
        domains=sorted(domains),
        metrics=metrics,
        filters=revised_filters,
    )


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

    Business outcomes use PlanBuildResult. Invalid workflow revision, provider failures,
    and guard or template failures propagate as in the initial planning path.
    """
    if type(revision) is not int or revision != current_plan.revision + 1:
        raise PlanBuildError("invalid_revision")
    operations = {op.op: op for op in current_plan.operations}
    comparing = OperationType.COMPARE_PERIOD in operations
    flagging = OperationType.FLAG_ROAS_GAP in operations
    if (
        comparing == flagging
        or current_plan.params.currency != "VND"
        or any(query.kind != QueryKind.TEMPLATE for query in current_plan.queries)
    ):
        analysis = PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
    elif not feedback.strip():
        analysis = _clarification()
    else:
        guardrails.log_injection_markers(feedback, source="plan_revision")  # chỉ log, không chặn
        if comparing:
            metrics = operations[OperationType.COMPARE_PERIOD].args.get("metrics")
            if (
                not isinstance(metrics, list)
                or len(metrics) != 1
                or not isinstance(metrics[0], str)
                or metrics[0] not in METRIC_REGISTRY
            ):
                raise PlanBuildError("invalid_plan_metrics")
        else:
            metrics = ["reported_roas", "reconciled_roas"]
        filters = AnalysisFilters.model_validate(
            current_plan.params.model_dump(include=set(AnalysisFilters.model_fields))
        )
        baseline = PlannerAnalysis(
            status=PlannerStatus.READY,
            intent=PlannerIntent.COMPARE_PERIOD if comparing else PlannerIntent.ROAS_GAP,
            domains=current_plan.domains,
            metrics=metrics,
            filters=filters,
        )
        prompt = (
            load_prompt("plan_revision.md")
            .replace("{{metrics}}", ", ".join(METRIC_REGISTRY))
            .replace("{{schema}}", json.dumps(_RevisionResponse.model_json_schema()))
        )
        messages = [
            SystemMessage(content=prompt),
            HumanMessage(
                content=json.dumps(
                    {
                        "original_ticket": ticket.model_dump(mode="json"),
                        "current_analysis": baseline.model_dump(mode="json"),
                        "analyst_feedback": feedback,
                    },
                    ensure_ascii=False,
                )
            ),
        ]
        analysis, _, _ = await _run_classifier(
            messages, llm, lambda content: _apply_changes(content, feedback, baseline, comparing=comparing)
        )
    return build_query_plan(
        analysis, validator=validator, max_rows_scanned=max_rows_scanned, revision=revision, selector=selector
    )
