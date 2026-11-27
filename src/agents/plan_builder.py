"""B03: turn a B02 analysis into a validated, parameterized plan."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Protocol

from src.agents.planner import PlannerAnalysis, channel_filter_issue
from src.agents.query_registry import METRIC_REGISTRY, Domain, PlannerIntent, normalize_channels
from src.agents.template_selector import JOIN_KEYS, BindValue, ExclusionNotSupportedError, Template, TemplateSelector
from src.models.schemas import (
    Error,
    Operation,
    OperationType,
    PlannerStatus,
    PlanParams,
    PreparedQuery,
    QueryCost,
    QueryPlan,
    QueryPlanStatus,
)

ROAS_METRICS = {"reported_roas", "reconciled_roas"}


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


@dataclass(frozen=True)
class _SelectedQuery:
    template: Template
    sql: str
    period: str
    query_id: str
    bindings: dict[str, BindValue]


def _period_label(start: date, end: date, grain: str) -> str | None:
    last = end - timedelta(days=1)
    if grain == "week":
        year, week, _ = start.isocalendar()
        return f"{year:04d}-W{week:02d}" if last.isocalendar()[:2] == (year, week) else None
    return f"{start.year:04d}-{start.month:02d}" if (start.year, start.month) == (last.year, last.month) else None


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
        return _unsupported("Yêu cầu nằm ngoài phạm vi phân tích hiện tại.")
    return PlanBuildResult(
        status=analysis.status,
        error=Error(
            code="needs_clarification", message="Cần làm rõ yêu cầu phân tích.", suggestions=analysis.suggestions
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

    comparing = analysis.intent == PlannerIntent.COMPARE_PERIOD
    flagging = analysis.intent == PlannerIntent.ROAS_GAP
    metric_names = set(analysis.metrics)
    if not (flagging or comparing):
        raise PlanBuildError("invalid_plan_intent")
    if (flagging and metric_names != ROAS_METRICS) or (comparing and len(analysis.metrics) != 1):
        raise PlanBuildError("invalid_plan_metrics")
    if len(metric_names) != len(analysis.metrics) or not metric_names.issubset(METRIC_REGISTRY):
        raise PlanBuildError("invalid_plan_metrics")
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
    if comparing != (params.compare_start is not None) or (not flagging and params.low_ratio is not None):
        raise PlanBuildError("invalid_plan_filters")
    channel_issue = channel_filter_issue(channels, excluded)
    if channel_issue:
        return _refused_analysis(channel_issue)
    if (channels or excluded) and Domain.MARKETING not in expected_domains:
        return _unsupported("SQL mẫu Sales chưa hỗ trợ lọc độc lập theo kênh.")

    windows = [(params.period_start, params.period_end)]
    if params.compare_start is not None and params.compare_end is not None:
        windows.append((params.compare_start, params.compare_end))
    periods: list[str] = []
    for start, end in windows:
        label = _period_label(start, end, params.grain)
        if label is None or label in periods:
            return _unsupported("Mỗi khoảng ngày phải nằm trong một kỳ riêng theo grain đã chọn.")
        periods.append(label)

    metrics = [name for name in METRIC_REGISTRY if name in metric_names]
    raw_metrics = {input_name for name in metrics for input_name in METRIC_REGISTRY[name].inputs}
    raw_metrics.update(name for name in metrics if not METRIC_REGISTRY[name].inputs)
    plan_metrics = [name for name in METRIC_REGISTRY if name in metric_names or name in raw_metrics]
    operations = _operations(metrics, domains)
    if flagging:
        operations.append(Operation(op=OperationType.FLAG_ROAS_GAP, args={}))
    if comparing:
        operations.append(Operation(
            op=OperationType.COMPARE_PERIOD,
            args={"base": periods[1], "target": periods[0], "metrics": metrics},
        ))

    selector = selector if selector is not None else TemplateSelector()
    try:
        templates = {
            domain: selector.select(domain, {name for name in raw_metrics if domain in METRIC_REGISTRY[name].domains})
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
    summary = f"{'Đối soát ROAS' if flagging else 'So sánh ' + metrics[0]} theo chiến dịch, kỳ {' và '.join(periods)}."
    plan = QueryPlan(
        status=status,
        revision=revision,
        domains=domains,
        metrics=plan_metrics,
        operations=operations,
        params=params,
        summary=summary,
        queries=queries,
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
