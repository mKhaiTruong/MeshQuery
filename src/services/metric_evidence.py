"""Turn a runtime query / rank / filter metric or trend_analysis plan and its raw domain results into report evidence.

    build_metric_evidence   totals for the summary writer (MetricReportInput)
    build_metric_table      one row per campaign (MetricTable), or per channel when scope is "channel"; same join / ROAS rules
    build_rank_table        build_metric_table sorted by value and cut to the plan's limit
    build_filter_table      build_metric_table rows meeting the plan's threshold, highest first
    build_trend_table       one metric per campaign × period (+ totals), each period by the same rules

Both go through `_load`, so the table and the summary never disagree on which
rows are valid or which campaigns are in scope.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from src.agents.query_registry import METRIC_REGISTRY, Domain
from src.agents.question_aliases import CHANNEL_DISPLAY
from src.models.manager_amount import AdjustedTotal, ManagerAmount
from src.models.schemas import (
    DomainResult,
    MetricRow,
    MetricTable,
    Operation,
    OperationType,
    QueryPlan,
    TrendRow,
    TrendTable,
)
from src.services.executor import clean_name
from src.services.metric_report import ChannelValue, LeftOut, MetricReportInput
from src.services.rank_report import campaign_labels

RAW_METRICS = frozenset({"ad_spend", "attributed_revenue", "reconciled_revenue"})
RATIO_METRICS = frozenset({"reported_roas", "reconciled_roas"})
# Proposal, pending team sign-off: ROAS evidence is rounded half-up to 2 decimal places.
ROAS_QUANTUM = Decimal("0.01")

_Rows = list[tuple[str, dict[str, Decimal]]]
_TABLE_OPERATIONS = frozenset({OperationType.QUERY_METRIC, OperationType.RANK_METRIC, OperationType.FILTER_METRIC})
_TREND_OPERATIONS = frozenset({OperationType.TREND_ANALYSIS})


class MetricEvidenceError(ValueError):
    """Plan or domain results cannot be turned into metric evidence."""


def metric_operation(plan: QueryPlan) -> Operation | None:
    """Return the operation that decides which report a plan gets (its last one).

    A compare_period plan with one metric from one domain has nothing to reconcile, so it
    reads as a trend_analysis over its two periods: "ROAS báo cáo tháng 11 so với tháng 10"
    gets the same table, summary and Gate 2 check as a trend. Until 2026-12-23 such a plan
    ran its queries but the report never contained the metric. Per channel, two domains read the
    same way: the reconciled rows of UC03 are campaigns.
    """
    operation = plan.operations[-1] if plan.operations else None
    if operation is None or operation.op != OperationType.COMPARE_PERIOD:
        return operation
    scope = {"scope": "channel"} if operation.args.get("scope") == "channel" else {}
    if len(plan.domains) != 1 and not scope:
        return operation
    metrics = operation.args.get("metrics") or []
    if len(metrics) != 1:
        return operation
    periods = sorted([operation.args["base"], operation.args["target"]])
    return Operation(op=OperationType.TREND_ANALYSIS, args={"metric": metrics[0], "periods": periods, **scope})


def _coverage(domains: Collection[Domain]) -> str:
    """Return the coverage MetricReportInput expects for a metric's domains."""
    if len(domains) > 1:
        return "marketing_left_join_sales"
    return "sales_attributed_campaigns" if Domain.SALES in domains else "marketing_campaigns"


def _decimal(value: object) -> Decimal:
    """Parse one raw numeric cell without going through float."""
    if isinstance(value, bool) or value is None:
        raise MetricEvidenceError("invalid_numeric_result")
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise MetricEvidenceError("invalid_numeric_result") from exc
    if not number.is_finite():
        raise MetricEvidenceError("invalid_numeric_result")
    return number


def _read_rows(result: DomainResult, columns: Collection[str], period: str) -> _Rows:
    """Return (campaign_id, {column: Decimal}) for every row of one domain result.

    Rows are checked like ReconciliationEngine: each row belongs to the query's
    period, a (period, campaign_id) key appears once, and ad_spend is not negative.
    """
    if not {"period", "campaign_id", *columns} <= set(result.columns):
        raise MetricEvidenceError("missing_metric_column")
    period_index = result.columns.index("period")
    campaign_index = result.columns.index("campaign_id")
    indexes = {name: result.columns.index(name) for name in columns}
    seen: set[str] = set()
    rows = []
    for row in result.rows:
        if row[period_index] != period:
            raise MetricEvidenceError("period_mismatch")
        campaign_id = row[campaign_index]
        if not isinstance(campaign_id, str) or not campaign_id.strip():
            raise MetricEvidenceError("invalid_campaign_id")
        if campaign_id in seen:
            raise MetricEvidenceError("duplicate_row")
        seen.add(campaign_id)
        values = {name: _decimal(row[index]) for name, index in indexes.items()}
        if values.get("ad_spend", Decimal(0)) < 0:
            raise MetricEvidenceError("negative_spend")
        rows.append((campaign_id, values))
    return rows


def build_metric_evidence(plan: QueryPlan, domain_results: Sequence[DomainResult]) -> MetricReportInput:
    """Build report evidence for a query_metric plan.

    Campaigns are those of the Marketing result when the metric uses Marketing
    (left join base), otherwise those of the Sales result. Raw metrics sum their
    column over these campaigns with Decimal. ROAS metrics divide the summed
    revenue by the summed ad_spend: reported_roas uses attributed_revenue,
    reconciled_roas uses Sales reconciled_revenue of Marketing campaigns only.

    Args:
        plan: Approved plan whose last operation is query_metric with
            args {"metric", "scope"}.
        domain_results: Exactly one result per plan query.

    Returns:
        Evidence for render_metric_summary. total_value is None when scope is
        "campaign", no campaign was returned, or a ROAS has zero total spend;
        ROAS values are rounded to ROAS_QUANTUM. Example:
        MetricReportInput(metric="reconciled_roas", period="2026-10",
        scope="total", coverage="marketing_left_join_sales", campaign_count=2,
        total_value=Decimal("1.33"), source_query_ids=("q_mkt_1", "q_sales_1")).

    Raises:
        MetricEvidenceError: The plan is not a supported query_metric plan,
            results do not match the plan's queries, any source returned
            source_error, or a row has a missing/invalid campaign_id or value,
            a period other than its query's, a duplicate (period, campaign_id)
            key, or a negative ad_spend.
    """
    loaded = _load(plan, domain_results, frozenset({OperationType.QUERY_METRIC}))
    total_value = loaded.total() if loaded.scope != "campaign" else None

    return MetricReportInput(
        metric=loaded.metric,
        period=loaded.period,
        scope=loaded.scope,
        coverage=_coverage(METRIC_REGISTRY[loaded.metric].domains),
        campaign_count=len(loaded.campaigns),
        by_channel=_channel_values(loaded),
        total_value=total_value,
        adjustment=_adjusted_total(plan, total_value),
        left_out=left_out_sales(plan, domain_results, [{query.period for query in plan.queries}]) if loaded.metric == "reconciled_roas" else None,
        source_query_ids=loaded.query_ids,
    )


def left_out_sales(plan: QueryPlan, domain_results: Sequence[DomainResult], windows: Sequence[Collection[str]]) -> LeftOut | None:
    """Return the Sales revenue a Reconciled ROAS does not count: its campaign has no Marketing row in the window.

    The contract keeps it out of ROAS but wants it reported (``sales_without_marketing_spend`` in catalog/data_products.yaml).
    Until 2026-12-27 nothing said so: 10/2026 read "doanh thu đối soát" 3.26 tỷ, "chi phí" 1 tỷ and "ROAS đối soát" 3.11.

    Args:
        plan: Approved plan the results belong to; the results must already have passed the report's own checks.
        domain_results: One result per plan query.
        windows: The periods behind each number of the report: every period at once for a span ("Q3/2026"), one each for a trend.

    Returns:
        One amount per window, or None when nothing is left out, Sales or Marketing was not asked, or the plan filters
        channels: Sales rows carry no channel, so "ran no ads" and "filtered away" would look the same.
    """
    if plan.params.channels or plan.params.exclude_channels or {query.domain for query in plan.queries} != set(Domain):
        return None
    results = {result.query_id: result for result in domain_results}
    names: dict[str, str | None] = {}
    missed: list[dict[str, Decimal]] = []
    for window in windows:
        advertised: set[str] = set()
        earned: dict[str, Decimal] = {}
        for query in plan.queries:
            if query.period not in window:
                continue
            result = results[query.query_id]
            if query.domain == Domain.MARKETING:
                advertised.update(campaign_id for campaign_id, _ in _read_rows(result, (), query.period))
                names |= {campaign_id: name for campaign_id, (name, _) in _labels(result).items()}
            else:
                for campaign_id, row in _read_rows(result, ("reconciled_revenue",), query.period):
                    earned[campaign_id] = earned.get(campaign_id, Decimal(0)) + row["reconciled_revenue"]
        missed.append({campaign_id: value for campaign_id, value in earned.items() if value and campaign_id not in advertised})
    if not any(missed):
        return None
    whole: dict[str, Decimal] = {}
    for window_missed in missed:
        for campaign_id, value in window_missed.items():
            whole[campaign_id] = whole.get(campaign_id, Decimal(0)) + value
    order = sorted(whole, key=lambda campaign_id: (-whole[campaign_id], campaign_id))
    rows = [MetricRow(campaign_id=clean_name(campaign_id) or "?", campaign_name=names.get(campaign_id)) for campaign_id in order]
    return LeftOut(values=tuple(sum(item.values(), Decimal(0)) if item else None for item in missed), sources=tuple(campaign_labels(rows)))


def build_metric_table(plan: QueryPlan, domain_results: Sequence[DomainResult]) -> MetricTable:
    """Build one row per campaign for a query / rank / filter metric plan, whatever the scope.

    Uses the same campaign base and checks as build_metric_evidence. Raw metrics
    take the campaign's own value. ROAS divides the campaign's revenue by its
    ad_spend; reconciled_roas counts 0 Sales revenue for a Marketing campaign
    with no Sales row (left join), and Sales-only campaigns are not listed.

    Args:
        plan: Approved plan whose last operation is query_metric, rank_metric or filter_metric.
        domain_results: Exactly one result per plan query.

    Returns:
        Table sorted by campaign_id. `value` is None for a ROAS with zero spend;
        ROAS values are rounded to ROAS_QUANTUM. `campaign_name` / `channel` come
        from the Marketing result and are None for a Sales-only metric. `total` is
        the number build_metric_evidence writes in the summary (scope "total" only);
        `adjustment` is the Manager's own amount applied to it. Example:
        MetricTable(metric="reconciled_roas", period="2026-10", unit="ratio",
        rows=[MetricRow(campaign_id="fb_1024", campaign_name="FB Q4",
        channel="facebook", value=Decimal("4.00"))]).

    Raises:
        MetricEvidenceError: Same cases as build_metric_evidence, except that a
            rank_metric or filter_metric operation is accepted too.
    """
    loaded = _load(plan, domain_results, _TABLE_OPERATIONS)
    rows = []
    for campaign_id in sorted(loaded.campaigns):
        name, channel = loaded.labels.get(campaign_id, (None, None))
        rows.append(
            MetricRow(campaign_id=campaign_id, campaign_name=name, channel=channel, value=loaded.metric_value(campaign_id))
        )
    unit = "ratio" if loaded.metric in RATIO_METRICS else "VND"
    # Xếp hạng / lọc theo kênh có thể chỉ còn một phần các kênh → không kèm số chung.
    total = loaded.total() if loaded.scope != "campaign" and plan.operations[-1].op == OperationType.QUERY_METRIC else None
    return MetricTable(
        metric=loaded.metric, period=loaded.period, unit=unit, rows=rows, total=total,
        group="channel" if loaded.scope == "channel" else "campaign", adjustment=_adjusted_total(plan, total),
    )


def _channel_values(loaded: "_Loaded") -> tuple[ChannelValue, ...]:
    """Channels of a per-channel plan, highest value first; a ROAS without spend goes last."""
    if loaded.scope != "channel":
        return ()
    values = [(loaded.labels[key][0] or key, loaded.metric_value(key)) for key in loaded.campaigns]
    values.sort(key=lambda item: (item[1] is None, -(item[1] or 0), item[0]))
    return tuple(ChannelValue(name=name, value=value) for name, value in values)


def _adjusted_total(plan: QueryPlan, total: Decimal | None) -> AdjustedTotal | None:
    """Cộng / trừ số tiền Manager đưa vào (``args["adjustment"]``); không có số tổng thì không có gì để tính.

    Raises:
        MetricEvidenceError: Phép tính hỏng, hoặc đặt trên ROAS / bảng từng chiến dịch.
    """
    args = plan.operations[-1].args
    raw = args.get("adjustment")
    if raw is None:
        return None
    if args.get("metric") in RATIO_METRICS or args.get("scope") != "total":
        raise MetricEvidenceError("invalid_adjustment")
    try:
        amount = ManagerAmount.model_validate(raw)
    except ValueError as exc:
        raise MetricEvidenceError("invalid_adjustment") from exc
    return None if total is None else AdjustedTotal(**amount.model_dump(), result=amount.applied_to(total))


def same_metric_table(stored: MetricTable | None, fresh: MetricTable | None) -> bool:
    """Bảng đã lưu có đúng là bảng vừa tính không; bảng lưu trước 2026-12-25 chưa có `total` thì chỉ so phần còn lại."""
    if stored is not None and fresh is not None and stored.total is None:
        fresh = fresh.model_copy(update={"total": None})
    return stored == fresh


def build_rank_table(plan: QueryPlan, domain_results: Sequence[DomainResult]) -> MetricTable:
    """Rank the campaigns of a rank_metric plan by value and keep the top `limit`.

    Starts from build_metric_table, drops rows whose value is None (ROAS with
    zero spend has no rank), sorts by value in the plan's direction and breaks
    ties by campaign_id ascending, then keeps the first `limit` rows.

    Args:
        plan: Approved plan whose last operation is rank_metric with args
            {"metric", "limit", "direction"}.
        domain_results: Exactly one result per plan query.

    Returns:
        MetricTable in rank order with at most `limit` rows; fewer when fewer
        campaigns have a value. Example for desc, limit 2:
        rows=[gg_2031 (200), fb_1024 (100.10)].

    Raises:
        MetricEvidenceError: The plan is not rank_metric, its limit / direction
            args are invalid, or any case of build_metric_table.
    """
    operation = plan.operations[-1]
    if operation.op != OperationType.RANK_METRIC:
        raise MetricEvidenceError("rank_metric_operation_required")
    limit, direction = operation.args.get("limit"), operation.args.get("direction")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100 or direction not in {"asc", "desc"}:
        raise MetricEvidenceError("invalid_rank_args")
    table = build_metric_table(plan, domain_results)
    ranked = [row for row in table.rows if row.value is not None]
    if direction == "desc":
        ranked.sort(key=lambda row: (-row.value, row.campaign_id))
    else:
        ranked.sort(key=lambda row: (row.value, row.campaign_id))
    return table.model_copy(update={"rows": ranked[:limit]})


_COMPARE = {
    "gt": lambda value, threshold: value > threshold,
    "gte": lambda value, threshold: value >= threshold,
    "lt": lambda value, threshold: value < threshold,
    "lte": lambda value, threshold: value <= threshold,
    "eq": lambda value, threshold: value == threshold,
}


def filter_threshold(plan: QueryPlan) -> tuple[str, Decimal]:
    """Return (operator, threshold) of a filter_metric plan after checking its args.

    Raises:
        MetricEvidenceError: The plan is not filter_metric, or operator / value /
            unit are invalid or the unit does not fit the metric (VND vs ratio).
    """
    operation = plan.operations[-1]
    if operation.op != OperationType.FILTER_METRIC:
        raise MetricEvidenceError("filter_metric_operation_required")
    metric, operator = operation.args.get("metric"), operation.args.get("operator")
    raw_value, unit = operation.args.get("value"), operation.args.get("unit")
    expected_unit = "ratio" if metric in RATIO_METRICS else "VND"
    if operator not in _COMPARE or not isinstance(raw_value, str) or unit != expected_unit:
        raise MetricEvidenceError("invalid_filter_args")
    try:
        threshold = Decimal(raw_value)
    except InvalidOperation as exc:
        raise MetricEvidenceError("invalid_filter_args") from exc
    if not threshold.is_finite():
        raise MetricEvidenceError("invalid_filter_args")
    return operator, threshold


def build_filter_table(plan: QueryPlan, domain_results: Sequence[DomainResult]) -> MetricTable:
    """Keep the campaigns of a filter_metric plan whose value meets the threshold.

    Starts from build_metric_table, drops rows whose value is None, keeps rows
    where `value <operator> threshold`, then sorts by value descending with ties
    by campaign_id ascending. ROAS is compared on its rounded value (the one the
    table and the summary show), so 2.495 → 2.50 does not pass `lt 2.5`.

    Args:
        plan: Approved plan whose last operation is filter_metric with args
            {"metric", "operator", "value" (Decimal string), "unit"}.
        domain_results: Exactly one result per plan query.

    Returns:
        MetricTable with only the matching rows, highest value first. Example for
        ad_spend gte "150": rows=[fb_1 (300), tt_1 (200)].

    Raises:
        MetricEvidenceError: Invalid filter args (see filter_threshold), or any
            case of build_metric_table.
    """
    operator, threshold = filter_threshold(plan)
    table = build_metric_table(plan, domain_results)
    keep = _COMPARE[operator]
    rows = [row for row in table.rows if row.value is not None and keep(row.value, threshold)]
    rows.sort(key=lambda row: (-row.value, row.campaign_id))
    return table.model_copy(update={"rows": rows})


def build_trend_table(plan: QueryPlan, domain_results: Sequence[DomainResult]) -> TrendTable:
    """Build one metric per campaign × period for a trend_analysis plan, plus a total per period.

    Each period is computed on its own queries with exactly the build_metric_table
    rules (_load): rows checked, Marketing left join Sales on period × campaign_id,
    Marketing campaign without Sales row → 0 revenue, ROAS rounded per campaign.

    Args:
        plan: Approved plan whose metric_operation is trend_analysis with args
            {"metric", "periods"}; periods ascending, one per query period.
        domain_results: Exactly one result per plan query (every domain × period).

    Returns:
        TrendTable with rows sorted by campaign_id over every campaign seen in any
        period. `values[i]` is None when the campaign has no base row in
        `periods[i]` (or ROAS with zero spend). `totals[i]` is the metric over that
        period's campaigns (ROAS = Σ revenue / Σ spend), None for an empty period.
        Example: periods=["2026-08", "2026-09", "2026-10"],
        rows=[TrendRow(campaign_id="fb_1", values=[Decimal("100"), None, Decimal("90")])],
        totals=[Decimal("100"), None, Decimal("90")].

    Raises:
        MetricEvidenceError: The plan is not trend_analysis, periods do not match
            the queries, results do not match the plan, or any case of _load.
    """
    operation = metric_operation(plan)
    if operation is None or operation.op != OperationType.TREND_ANALYSIS:
        raise MetricEvidenceError("trend_analysis_operation_required")
    return _trend_table(plan, domain_results, operation)


def build_comparison_tables(plan: QueryPlan, domain_results: Sequence[DomainResult]) -> list[TrendTable]:
    """Build one two-period table (base, target) per metric of a compare_period plan.

    Same numbers and rounding as a trend over the same two periods. Each metric only reads
    the queries of its own domains, so Reported ROAS is not affected by Sales rows.

    Raises:
        MetricEvidenceError: The last operation is not compare_period, it names no metric,
            or any case of build_trend_table.
    """
    last = plan.operations[-1] if plan.operations else None
    if last is None or last.op != OperationType.COMPARE_PERIOD:
        raise MetricEvidenceError("compare_period_operation_required")
    metrics = last.args.get("metrics") or [name for name in plan.metrics if name in METRIC_REGISTRY]
    if not metrics or any(metric not in METRIC_REGISTRY for metric in metrics):
        raise MetricEvidenceError("unsupported_metric")
    periods = sorted([last.args["base"], last.args["target"]])
    tables = []
    for metric in metrics:
        queries = [query for query in plan.queries if query.domain in METRIC_REGISTRY[metric].domains]
        ids = {query.query_id for query in queries}
        operation = Operation(op=OperationType.TREND_ANALYSIS, args={"metric": metric, "periods": periods})
        tables.append(_trend_table(
            plan.model_copy(update={"queries": queries}), [item for item in domain_results if item.query_id in ids], operation,
        ))
    return tables


def _trend_table(plan: QueryPlan, domain_results: Sequence[DomainResult], operation: Operation) -> TrendTable:
    """Build the table of one trend_analysis operation; see build_trend_table."""
    periods = operation.args.get("periods")
    query_periods = {query.period for query in plan.queries}
    if (
        not isinstance(periods, list)
        or len(set(periods)) != len(periods)
        or set(periods) != query_periods
        or periods != sorted(periods)
    ):
        raise MetricEvidenceError("invalid_trend_args")
    results = {result.query_id: result for result in domain_results}
    if len(results) != len(domain_results) or set(results) != {query.query_id for query in plan.queries}:
        raise MetricEvidenceError("domain_results_mismatch")

    loaded_by_period = []
    for period in periods:
        queries = [query for query in plan.queries if query.period == period]
        period_plan = plan.model_copy(update={"queries": queries, "operations": [operation]})
        loaded_by_period.append(_load(period_plan, [results[query.query_id] for query in queries], _TREND_OPERATIONS))

    labels: dict[str, tuple[str | None, str | None]] = {}
    for loaded in loaded_by_period:  # kỳ sau ghi đè kỳ trước: tên / kênh mới nhất
        labels.update({campaign_id: label for campaign_id, label in loaded.labels.items() if any(label)})
    campaigns = sorted(set().union(*(loaded.campaigns for loaded in loaded_by_period)))
    rows = [
        TrendRow(
            campaign_id=campaign_id,
            campaign_name=labels.get(campaign_id, (None, None))[0],
            channel=labels.get(campaign_id, (None, None))[1],
            values=[
                loaded.metric_value(campaign_id) if campaign_id in loaded.campaigns else None
                for loaded in loaded_by_period
            ],
        )
        for campaign_id in campaigns
    ]
    metric = loaded_by_period[0].metric
    return TrendTable(
        metric=metric,
        unit="ratio" if metric in RATIO_METRICS else "VND",
        periods=periods,
        rows=rows,
        totals=[loaded.total() for loaded in loaded_by_period],
        group="channel" if loaded_by_period[0].scope == "channel" else "campaign",
    )


def _ratio(numerator: Decimal, denominator: Decimal) -> Decimal | None:
    """Return a rounded ROAS, or None when spend is zero."""
    if denominator == 0:
        return None
    return (numerator / denominator).quantize(ROAS_QUANTUM, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class _Loaded:
    """Validated query_metric inputs shared by the summary and the table.

    ``campaigns`` holds the row keys: campaign ids, or channel names when ``scope`` is "channel".
    """

    metric: str
    scope: str
    period: str
    query_ids: tuple[str, ...]
    inputs: tuple[str, ...]
    values: dict[Domain, dict[str, dict[str, Decimal]]]
    campaigns: frozenset[str]
    labels: dict[str, tuple[str | None, str | None]]

    def value_of(self, name: str, campaign_id: str) -> Decimal:
        """Return one campaign's column value; 0 when its domain has no row (left join)."""
        domain = next(iter(METRIC_REGISTRY[name].domains))
        row = self.values[domain].get(campaign_id)
        return row[name] if row is not None else Decimal(0)

    def total_of(self, name: str) -> Decimal:
        """Sum one column over the base campaigns."""
        return sum((self.value_of(name, campaign_id) for campaign_id in self.campaigns), Decimal(0))

    def metric_value(self, campaign_id: str) -> Decimal | None:
        """Return the metric of one base campaign: its raw value, or its rounded ROAS (None when spend is 0)."""
        if self.metric in RAW_METRICS:
            return self.value_of(self.metric, campaign_id)
        numerator, denominator = self.inputs
        return _ratio(self.value_of(numerator, campaign_id), self.value_of(denominator, campaign_id))

    def total(self) -> Decimal | None:
        """Return the metric over all base campaigns (ROAS = Σ revenue / Σ spend); None when there is none."""
        if not self.campaigns:
            return None
        if self.metric in RAW_METRICS:
            return self.total_of(self.metric)
        numerator, denominator = self.inputs
        return _ratio(self.total_of(numerator), self.total_of(denominator))


def _labels(result: DomainResult) -> dict[str, tuple[str | None, str | None]]:
    """Read optional campaign_name / channel per campaign from a Marketing result."""
    columns = result.columns
    campaign_index = columns.index("campaign_id")
    name_index = columns.index("campaign_name") if "campaign_name" in columns else None
    channel_index = columns.index("channel") if "channel" in columns else None

    def text_at(row: list, index: int | None) -> str | None:
        value = row[index] if index is not None else None
        return value if isinstance(value, str) and value.strip() else None

    return {row[campaign_index]: (text_at(row, name_index), text_at(row, channel_index)) for row in result.rows}


_NO_CHANNEL = "Không rõ kênh"


def _roll_up(
    values: dict[Domain, dict[str, dict[str, Decimal]]], labels: dict[str, tuple[str | None, str | None]],
) -> tuple[dict[Domain, dict[str, dict[str, Decimal]]], dict[str, tuple[str | None, str | None]]]:
    """Add campaign rows up per channel; Sales rows of a campaign Marketing does not list stay out, as in the table per campaign."""
    if Domain.MARKETING not in values:
        raise MetricEvidenceError("channel_scope_requires_marketing")
    channel_of = {campaign: labels.get(campaign, (None, None))[1] or _NO_CHANNEL for campaign in values[Domain.MARKETING]}
    rolled: dict[Domain, dict[str, dict[str, Decimal]]] = {}
    for domain, rows in values.items():
        channels = rolled.setdefault(domain, {})
        for campaign, row in rows.items():
            if campaign in channel_of:
                summed = channels.setdefault(channel_of[campaign], dict.fromkeys(row, Decimal(0)))
                for name, value in row.items():
                    summed[name] += value
    return rolled, {channel: (CHANNEL_DISPLAY.get(channel, channel), channel) for channel in channel_of.values()}


def _load(plan: QueryPlan, domain_results: Sequence[DomainResult], operations: frozenset[OperationType]) -> _Loaded:
    """Validate a metric plan (last op in `operations`) against its results and index rows by domain and campaign."""
    operation = plan.operations[-1]
    if operation.op not in operations:
        raise MetricEvidenceError(
            "query_metric_operation_required" if operations == {OperationType.QUERY_METRIC} else "metric_operation_required"
        )
    # rank / filter / trend luôn theo từng campaign, không có scope trong args.
    metric, scope = operation.args.get("metric"), operation.args.get("scope", "campaign")
    if metric not in RAW_METRICS | RATIO_METRICS:
        raise MetricEvidenceError("unsupported_metric")

    results = {result.query_id: result for result in domain_results}
    query_ids = tuple(query.query_id for query in plan.queries)
    if len(results) != len(domain_results) or set(results) != set(query_ids):
        raise MetricEvidenceError("domain_results_mismatch")
    if any(result.status == "source_error" for result in domain_results):
        raise MetricEvidenceError("source_error")

    # query_metric cộng dồn ("Q3/2026"): args["period"] là nhãn cả khoảng, mỗi domain có 1 query / tháng.
    # Cộng từng cột theo campaign qua các tháng → ROAS của _Loaded = Σ doanh thu / Σ spend trên cả khoảng.
    span = operation.args.get("period") if operation.op == OperationType.QUERY_METRIC else None
    inputs = METRIC_REGISTRY[metric].inputs or (metric,)
    values: dict[Domain, dict[str, dict[str, Decimal]]] = {}
    labels: dict[str, tuple[str | None, str | None]] = {}
    seen_periods: set[tuple[Domain, str]] = set()
    for query in plan.queries:
        result = results[query.query_id]
        key = (query.domain, query.period)
        if result.domain != query.domain or key in seen_periods or (span is None and query.domain in values):
            raise MetricEvidenceError("domain_results_mismatch")
        seen_periods.add(key)
        columns = [name for name in inputs if query.domain in METRIC_REGISTRY[name].domains]
        totals = values.setdefault(query.domain, {})
        for campaign_id, row in _read_rows(result, columns, query.period):
            summed = totals.setdefault(campaign_id, dict.fromkeys(columns, Decimal(0)))
            for name, value in row.items():
                summed[name] += value
        if query.domain == Domain.MARKETING:
            labels.update(_labels(result))

    if scope == "channel":
        values, labels = _roll_up(values, labels)
    base = Domain.MARKETING if Domain.MARKETING in values else Domain.SALES
    return _Loaded(
        metric=metric,
        scope=scope,
        period=span or plan.queries[0].period,
        query_ids=query_ids,
        inputs=inputs,
        values=values,
        campaigns=frozenset(values[base]),
        labels=labels,
    )
