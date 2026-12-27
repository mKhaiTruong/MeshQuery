"""B03: turn a B02 analysis into a validated, parameterized plan."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Protocol

from src.agents.capability_parameters import SHORTEST_SERIES, is_full_grain_period, trend_windows
from src.agents.capability_proposal import CapabilityProposal, ProposalWindow
from src.agents.capability_registry import CAPABILITY_REGISTRY
from src.agents.planner import PlannerAnalysis, channel_filter_issue
from src.agents.query_registry import METRIC_REGISTRY, Domain, PlannerIntent, normalize_channels
from src.agents.template_selector import JOIN_KEYS, BindValue, ExclusionNotSupportedError, Template, TemplateSelector
from src.models.manager_amount import ManagerAmount
from src.models.schemas import (
    Error,
    Operation,
    OperationType,
    PlannerStatus,
    PlanParams,
    PreparedQuery,
    ProposalSlots,
    QueryCost,
    QueryPlan,
    QueryPlanStatus,
)


class PlanBuildError(ValueError):
    """Technical B03 failure. The message is safe to pass to the calling service."""


class WriteNotAllowedError(PlanBuildError):
    """The AST is not exactly one read-only SELECT."""


class QueryValidator(Protocol):
    """Pre-Gate-1 SQL Guard dependency. Methods raise on failure."""

    def validate_sql(self, domain: Domain, sql: str) -> None:
        """Parse PostgreSQL SQL and check read-only AST and domain policy."""
        ...

    def estimate_rows(self, domain: Domain, sql: str, params: Mapping[str, BindValue]) -> int:
        """Run bound EXPLAIN without ANALYZE using the domain's read-only connection."""
        ...


@dataclass(frozen=True)
class PlanBuildResult:
    """Internal handoff. Bound parameters are separate from the API schema."""

    status: PlannerStatus | QueryPlanStatus
    plan: QueryPlan | None = None
    error: Error | None = None
    bindings: dict[str, dict[str, BindValue]] = field(default_factory=dict)
    proposal: CapabilityProposal | None = None


@dataclass(frozen=True)
class _SelectedQuery:
    template: Template
    sql: str
    period: str
    query_id: str
    bindings: dict[str, BindValue]


_BUCKET_LABEL = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2]|W[0-9]{2})")
_MAX_CUMULATIVE_PERIODS = 12  # cùng trần với trend_analysis (max_periods=12)


def _span_windows(start: date, end: date, grain: str) -> list[tuple[date, date]]:
    """Split [start, end) into one window per whole month / ISO week; empty when it does not start and end on one."""
    return trend_windows(start, end, grain, minimum=1, maximum=2000)


def _period_label(start: date, end: date, grain: str) -> str | None:
    """Return the label of one whole grain period, or of a span of whole months / weeks.

    Safety net behind the Planner's period check: a range that is not whole periods
    ("01/10 → 16/10", a single day, "15/08 → 01/11") gets None, so it is never
    reported as the full month or as a month span.

    Args:
        start: First day of the period, inclusive.
        end: Day after the last day, exclusive.
        grain: "month" or "week".

    Returns:
        "2026-10" / "2026-W03" for exactly one month / ISO week (the query period
        format); with grain month, "Q3/2026" for an exact quarter and "08–09/2026" or
        "11/2026–01/2027" for other spans of whole months (query_metric cộng dồn);
        with grain week, "W36–W38/2026" or "W52/2026–W02/2027"; None otherwise.
    """
    if is_full_grain_period(start, end, grain):
        if grain == "week":
            year, week, _ = start.isocalendar()
            return f"{year:04d}-W{week:02d}"
        return f"{start.year:04d}-{start.month:02d}"
    windows = _span_windows(start, end, grain)
    if len(windows) < 2:
        return None
    last = windows[-1][0]
    if grain == "week":
        (first_year, first_week, _), (last_year, last_week, _) = start.isocalendar(), last.isocalendar()
        return f"W{first_week:02d}{'' if first_year == last_year else f'/{first_year:04d}'}–W{last_week:02d}/{last_year:04d}"
    if len(windows) == 3 and start.year == last.year and start.month % 3 == 1:
        return f"Q{start.month // 3 + 1}/{start.year:04d}"
    if start.year == last.year:
        return f"{start.month:02d}–{last.month:02d}/{start.year:04d}"
    return f"{start.month:02d}/{start.year:04d}–{last.month:02d}/{last.year:04d}"


_CHANNEL_DISPLAY = {"facebook": "Facebook", "google": "Google", "tiktok": "TikTok", "email": "Email"}
_SINGLE_MONTH_LABEL = re.compile(r"([0-9]{4})-(0[1-9]|1[0-2])")
_SPAN_LABEL = re.compile(r"(W?)([0-9]{2})(?:/([0-9]{4}))?–W?([0-9]{2})/([0-9]{4})")
CLARIFICATION_MESSAGE = "Cần làm rõ yêu cầu phân tích."  # message chung khi hỏi lại bằng chip (không có proposal)


def _period_text(label: str) -> str:
    """Turn a `_period_label` result into the Vietnamese phrase of the proposal sentence.

    Months drop the leading zero everywhere: "tháng 8/2026", "tháng 8–9/2026",
    "tháng 11/2026–1/2027". A span of weeks reads "tuần 36–38/2026"; quarters and single ISO weeks keep their label.
    """
    if month := _SINGLE_MONTH_LABEL.fullmatch(label):
        return f"tháng {int(month[2])}/{month[1]}"
    if span := _SPAN_LABEL.fullmatch(label):
        week, first, first_year, last, last_year = span.groups()
        start = f"{int(first)}/{first_year}" if first_year else str(int(first))
        return f"{'tuần' if week else 'tháng'} {start}–{int(last)}/{last_year}"
    return label  # Q3/2026, 2026-W43


def _channel_list(channels: list[str]) -> str:
    names = [_CHANNEL_DISPLAY.get(code, code) for code in channels]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} và {names[-1]}"


def render_interpretation(slots: ProposalSlots, metric_label: str, amount: ManagerAmount | None = None) -> str:
    """Render the proposal sentence the Manager confirms, from slots only (contract mục 5 › Proposal).

    Template: "Ý bạn là: <nhãn metric> <kỳ>, <phạm vi kênh>?". The channel clause is
    "chỉ kênh X", "không tính X và Y", or "chỉ kênh X, không tính Y" when both lists are set;
    it is dropped entirely when neither is set (every channel).

    Args:
        slots: Filled slots; `period` is a `_period_label` result such as "2026-10" or "Q3/2026".
        metric_label: Vietnamese metric name from the catalog `display_names`, e.g. "ROAS đối soát".
        amount: Amount the Manager adds / subtracts, said right after the period ("…, trừ 20.000.000đ").

    Returns:
        The sentence, e.g. "Ý bạn là: ROAS đối soát tháng 10/2026, không tính Facebook?".
    """
    scope = [amount.phrase] if amount else []
    if slots.channels:
        scope.append(f"chỉ kênh {_channel_list(slots.channels)}")
    if slots.exclude_channels:
        scope.append(f"không tính {_channel_list(slots.exclude_channels)}")
    clause = "".join(f", {part}" for part in scope)
    return f"Ý bạn là: {metric_label} {_period_text(slots.period)}{clause}?"


def _operations(metrics: list[str], domains: list[Domain]) -> list[Operation]:
    operations = [Operation(op=OperationType.AGGREGATE, args={"by": list(JOIN_KEYS)})]
    if len(domains) == 2:
        operations.append(Operation(op=OperationType.JOIN, args={"on": list(JOIN_KEYS), "how": "left"}))
    for metric in metrics:
        inputs = METRIC_REGISTRY[metric].inputs
        if inputs:
            numerator, denominator = inputs
            operations.append(Operation(op=OperationType.RATIO, args={"name": metric, "num": numerator, "den": denominator}))
    return operations


def _unsupported(message: str, *, write: bool = False) -> PlanBuildResult:
    return PlanBuildResult(
        status=PlannerStatus.UNSUPPORTED,
        error=Error(code="write_not_allowed" if write else "unsupported", message=message),
    )


def _refused_analysis(analysis: PlannerAnalysis) -> PlanBuildResult:
    if analysis.status == PlannerStatus.UNSUPPORTED:
        return _unsupported(analysis.unsupported_message or "Yêu cầu nằm ngoài phạm vi phân tích hiện tại.")
    return PlanBuildResult(
        status=analysis.status,
        error=Error(
            code="needs_clarification", message=CLARIFICATION_MESSAGE, suggestions=analysis.suggestions
        ),
    )


def build_query_plan(
    analysis: PlannerAnalysis,
    *,
    validator: QueryValidator,
    max_rows_scanned: int,
    revision: int = 1,
    selector: TemplateSelector | None = None,
) -> PlanBuildResult:
    """Build a plan using the caller's validator and per-query scan limit.

    Reuse each selected template across periods. Validate all template ASTs
    before requesting any estimates, then estimate each bound query separately.
    """
    if analysis.status != PlannerStatus.READY:
        return _refused_analysis(analysis)

    if type(max_rows_scanned) is not int or max_rows_scanned <= 0:
        raise PlanBuildError("invalid_cost_limit")
    if type(revision) is not int or revision < 1:
        raise PlanBuildError("invalid_revision")

    capability = CAPABILITY_REGISTRY.get(analysis.intent)
    metric_names = set(analysis.metrics)
    if capability is None:
        raise PlanBuildError("invalid_plan_intent")
    if not capability.accepts_metrics(analysis.metrics):
        raise PlanBuildError("invalid_plan_metrics")
    if not capability.accepts_scope(analysis.metric_scope):
        raise PlanBuildError("invalid_metric_scope")
    if (
        (analysis.ranking is not None) != (analysis.intent == PlannerIntent.RANK_METRIC)
        or (analysis.threshold is not None) != (analysis.intent == PlannerIntent.FILTER_METRIC)
        or (analysis.trend_periods is not None) != (capability.max_periods is not None)
    ):
        raise PlanBuildError("invalid_capability_parameters")
    if analysis.amount is not None and (
        analysis.intent != PlannerIntent.QUERY_METRIC or analysis.metric_scope != "total"
        or METRIC_REGISTRY[analysis.metrics[0]].inputs
    ):
        raise PlanBuildError("invalid_capability_parameters")
    if analysis.threshold is not None:
        unit = "ratio" if METRIC_REGISTRY[analysis.metrics[0]].inputs else "VND"
        if analysis.threshold.unit != unit:
            raise PlanBuildError("invalid_threshold_unit")
    expected_domains = set().union(*(METRIC_REGISTRY[name].domains for name in metric_names))
    if len(analysis.domains) != len(expected_domains) or set(analysis.domains) != expected_domains:
        raise PlanBuildError("invalid_plan_domains")
    domains = [domain for domain in Domain if domain in expected_domains]

    filters = analysis.filters
    if filters is None:
        raise PlanBuildError("missing_plan_filters")
    try:
        channels = normalize_channels(filters.channels)
        excluded = normalize_channels(filters.exclude_channels)
        params = PlanParams(
            **filters.model_dump(exclude_none=True, exclude={"channels", "exclude_channels"}),
            channels=channels,
            exclude_channels=excluded,
            attribution="linear",
            currency="VND",
        )
    except ValueError as exc:
        raise PlanBuildError("invalid_plan_filters") from exc
    comparing = capability.periods == 2
    if (
        params.grain not in capability.grains
        or comparing != (params.compare_start is not None)
        or (not capability.allows_low_ratio and params.low_ratio is not None)
    ):
        raise PlanBuildError("invalid_plan_filters")
    channel_issue = channel_filter_issue(channels, excluded)
    if channel_issue:
        return _refused_analysis(channel_issue)
    if (channels or excluded or analysis.metric_scope == "channel") and capability.channel_domain not in expected_domains:
        return _unsupported("SQL mẫu Sales chưa hỗ trợ lọc độc lập theo kênh.")

    windows = [(params.period_start, params.period_end)]
    # query_metric trên nhiều tháng / tuần ("gộp T8 + T9", "Q3/2026"): mỗi kỳ 1 query (SQL template group theo kỳ),
    # evidence cộng dồn theo campaign; span_label là nhãn cả khoảng cho summary / báo cáo.
    span_label = None
    if analysis.intent == PlannerIntent.QUERY_METRIC:
        label = _period_label(params.period_start, params.period_end, params.grain)
        if label is not None and not _BUCKET_LABEL.fullmatch(label):
            parts = _span_windows(params.period_start, params.period_end, params.grain)
            if len(parts) > _MAX_CUMULATIVE_PERIODS:
                unit = "tuần" if params.grain == "week" else "tháng"
                return _unsupported(f"Khoảng cộng dồn tối đa {_MAX_CUMULATIVE_PERIODS} {unit}.")
            span_label, windows = label, parts
    if params.compare_start is not None and params.compare_end is not None:
        windows.append((params.compare_start, params.compare_end))
    if capability.max_periods is not None:
        windows = trend_windows(
            params.period_start, params.period_end, params.grain,
            minimum=SHORTEST_SERIES, maximum=capability.max_periods,
        )
        if not windows or windows != analysis.trend_periods:
            raise PlanBuildError("invalid_trend_periods")
    periods: list[str] = []
    for start, end in windows:
        label = _period_label(start, end, params.grain)
        if label is None or not _BUCKET_LABEL.fullmatch(label) or label in periods:
            unit = "tuần" if params.grain == "week" else "tháng"
            return _unsupported(f"Câu này chỉ tính được trên đúng 1 {unit} trọn vẹn, chưa gộp được nhiều {unit}. Hãy hỏi từng {unit}.")
        periods.append(label)

    metrics = [name for name in METRIC_REGISTRY if name in metric_names]
    raw_metrics = {input_name for name in metrics for input_name in METRIC_REGISTRY[name].inputs}
    raw_metrics.update(name for name in metrics if not METRIC_REGISTRY[name].inputs)
    required_columns = {
        domain: {name for name in raw_metrics if domain in METRIC_REGISTRY[name].domains}
        for domain in domains
    }
    if capability.availability(expected_domains) == "integration_pending":
        proposal = CapabilityProposal(
            capability=analysis.intent,
            metric=metrics[0],
            domains=tuple(domains),
            grain=params.grain,
            windows=tuple(
                ProposalWindow(period=label, start=start, end=end)
                for label, (start, end) in zip(periods, windows, strict=True)
            ),
            required_columns={domain: tuple(sorted(columns.union(JOIN_KEYS))) for domain, columns in required_columns.items()},
            channels=tuple(channels or ()),
            exclude_channels=tuple(excluded or ()),
            operation=capability.operation,
            metric_scope=analysis.metric_scope or "campaign",
            ranking=analysis.ranking,
            threshold=analysis.threshold,
        )
        return PlanBuildResult(
            status=PlannerStatus.UNSUPPORTED,
            error=Error(code="unsupported", message="Đã phân tích yêu cầu. Capability này đang chờ tích hợp báo cáo."),
            proposal=proposal,
        )
    plan_metrics = [name for name in METRIC_REGISTRY if name in metric_names or name in raw_metrics]
    operations = _operations(metrics, domains)
    operation_args = {}
    if comparing:
        operation_args = {"base": periods[1], "target": periods[0], "metrics": metrics}
    elif analysis.intent == PlannerIntent.QUERY_METRIC:
        operation_args = {"metric": metrics[0], "scope": analysis.metric_scope or "campaign"}
        if span_label is not None:
            # Nhãn cả khoảng; evidence cộng dồn các query tháng trong periods (ROAS = Σ tử / Σ mẫu).
            operation_args["period"] = span_label
        if analysis.amount is not None:  # số tiền của Manager, cộng / trừ sau khi có số tổng (metric_evidence)
            operation_args["adjustment"] = analysis.amount.model_dump(mode="json", exclude_none=True)
    elif analysis.intent == PlannerIntent.RANK_METRIC:
        operation_args = {"metric": metrics[0], "limit": analysis.ranking.limit, "direction": analysis.ranking.direction}
    elif analysis.intent == PlannerIntent.TREND_ANALYSIS:
        # periods theo thứ tự thời gian tăng dần (trend_windows), cùng nhãn với query.period.
        operation_args = {"metric": metrics[0], "periods": periods}
    elif analysis.intent == PlannerIntent.FILTER_METRIC:
        threshold = analysis.threshold
        # value là chuỗi Decimal (format "f", không mũ) để args JSON không mất chữ số.
        operation_args = {
            "metric": metrics[0], "operator": threshold.operator, "value": format(threshold.value, "f"), "unit": threshold.unit,
        }
    if analysis.metric_scope == "channel":
        operation_args["scope"] = "channel"  # mọi loại câu: cộng dòng theo kênh; vắng = từng chiến dịch như trước
    operations.append(Operation(op=OperationType(capability.operation), args=operation_args))

    selector = selector if selector is not None else TemplateSelector()
    try:
        templates = {
            domain: selector.select(domain, required_columns[domain])
            for domain in domains
        }
    except ExclusionNotSupportedError:
        if excluded:
            return _unsupported("SQL mẫu Marketing chưa hỗ trợ loại trừ kênh.")
        raise
    selected = [
        _SelectedQuery(
            template, sql, period, f"{template.demo_query_id[:-1]}{index}", selector.bind(domain, params, start, end)
        )
        for index, (period, (start, end)) in enumerate(zip(periods, windows, strict=True), 1)
        for domain, (template, sql) in templates.items()
    ]
    try:
        for domain, (_, sql) in templates.items():
            validator.validate_sql(domain, sql)
    except WriteNotAllowedError:
        return _unsupported("SQL mẫu phải là một câu SELECT chỉ đọc.", write=True)
    except Exception as exc:
        raise PlanBuildError("sql_validation_failed") from exc

    queries = []
    for query in selected:
        template = query.template
        try:
            cost = QueryCost(rows_scanned=validator.estimate_rows(template.domain, query.sql, query.bindings))
        except Exception as exc:
            raise PlanBuildError("sql_cost_estimation_failed") from exc
        queries.append(PreparedQuery(
            query_id=query.query_id,
            domain=template.domain,
            period=query.period,
            source=template.source,
            template_id=template.template_id,
            template_version=template.template_version,
            kind=template.kind,
            sql=query.sql,
            est_cost=cost,
        ))

    too_broad = any(query.est_cost.rows_scanned > max_rows_scanned for query in queries)
    status = QueryPlanStatus.TOO_BROAD if too_broad else QueryPlanStatus.AWAITING_APPROVAL
    description = capability.summary_label
    if not capability.allows_low_ratio:
        description += f" {metrics[0]}"
    period_text = f"{span_label} (cộng dồn {len(periods)} tháng)" if span_label else " và ".join(periods)
    split = "kênh" if analysis.metric_scope == "channel" else "chiến dịch"
    summary = f"{description} theo {split}, kỳ {period_text}{f', {analysis.amount.phrase}' if analysis.amount else ''}."
    plan = QueryPlan(
        status=status,
        revision=revision,
        domains=domains,
        metrics=plan_metrics,
        operations=operations,
        params=params,
        summary=summary,
        queries=queries,
        asked_range=analysis.asked_range,
    )
    error = Error(
        code="too_broad",
        message="Ước lượng số dòng quét vượt ngưỡng cho phép.",
        suggestions=["Thu hẹp khoảng ngày hoặc chọn kênh cần phân tích."],
    ) if too_broad else None
    return PlanBuildResult(
        status=status if too_broad else PlannerStatus.READY,
        plan=plan,
        error=error,
        bindings={query.query_id: query.bindings for query in selected},
    )
