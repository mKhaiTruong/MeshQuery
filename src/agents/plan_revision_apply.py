"""Plan revision: apply validated changes to the current analysis (split from plan_revision.py, which re-exports it)."""

import re
from decimal import Decimal
from typing import Any

from pydantic import ValidationError

from src.agents.capability_parameters import (
    SHORTEST_SERIES,
    RankingParameters,
    ThresholdParameters,
    trend_windows,
)
from src.agents.capability_registry import CAPABILITY_REGISTRY, CapabilityDefinition
from src.agents.plan_builder import PlanBuildError
from src.agents.plan_revision_models import _EDIT_CLAUSE_SPLIT, _RevisionResponse
from src.agents.plan_revision_signals import (
    _channel_edits_match,
    _channel_in_feedback,
    _feedback_low_ratio,
    _feedback_period,
    _feedback_signals_agree,
    _metric_edit_matches,
    _revised_ranking,
    _revised_threshold,
    _unknown_channel,
)
from src.agents.planner import (
    AnalysisFilters,
    PlannerAnalysis,
    channel_filter_issue,
)
from src.agents.query_registry import (
    METRIC_REGISTRY,
    PlannerIntent,
    catalog_channel,
    normalize_channels,
)
from src.models.manager_amount import ManagerAmount
from src.models.schemas import PlannerStatus, QueryPlan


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
        minimum=SHORTEST_SERIES, maximum=capability.max_periods,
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
        amount = ManagerAmount.model_validate(args["adjustment"]) if args.get("adjustment") else None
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
        if args.get("scope") == "channel":
            parameters["metric_scope"] = "channel"
        if capability.max_periods is not None:
            parameters["trend_periods"] = _trend_periods(capability, filters)
        return PlannerAnalysis(
            status=PlannerStatus.READY,
            intent=intent,
            domains=current_plan.domains,
            metrics=metrics,
            filters=filters,
            **parameters,
        ).with_amount(amount)  # Analyst đổi kỳ / kênh thì phép tính của Manager vẫn còn
    except (KeyError, TypeError, ValueError, ArithmeticError):
        raise PlanBuildError("invalid_capability_parameters") from None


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
        2–12 buckets; otherwise a copy of ``baseline`` where fields not edited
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
