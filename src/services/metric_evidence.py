"""Turn a runtime query_metric plan and its raw domain results into metric report evidence."""

from collections.abc import Collection, Sequence
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from src.agents.query_registry import METRIC_REGISTRY, Domain
from src.models.schemas import DomainResult, OperationType, QueryPlan
from src.services.metric_report import MetricReportInput

RAW_METRICS = frozenset({"ad_spend", "attributed_revenue", "reconciled_revenue"})
RATIO_METRICS = frozenset({"reported_roas", "reconciled_roas"})
# Proposal, pending team sign-off: ROAS evidence is rounded half-up to 2 decimal places.
ROAS_QUANTUM = Decimal("0.01")

_Rows = list[tuple[str, dict[str, Decimal]]]


class MetricEvidenceError(ValueError):
    """Plan or domain results cannot be turned into metric evidence."""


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
    operation = plan.operations[-1]
    if operation.op != OperationType.QUERY_METRIC:
        raise MetricEvidenceError("query_metric_operation_required")
    metric, scope = operation.args.get("metric"), operation.args.get("scope")
    if metric not in RAW_METRICS | RATIO_METRICS:
        raise MetricEvidenceError("unsupported_metric")

    results = {result.query_id: result for result in domain_results}
    query_ids = tuple(query.query_id for query in plan.queries)
    if len(results) != len(domain_results) or set(results) != set(query_ids):
        raise MetricEvidenceError("domain_results_mismatch")
    if any(result.status == "source_error" for result in domain_results):
        raise MetricEvidenceError("source_error")

    inputs = METRIC_REGISTRY[metric].inputs or (metric,)
    rows_by_domain: dict[Domain, _Rows] = {}
    for query in plan.queries:
        result = results[query.query_id]
        if result.domain != query.domain or query.domain in rows_by_domain:
            raise MetricEvidenceError("domain_results_mismatch")
        columns = [name for name in inputs if query.domain in METRIC_REGISTRY[name].domains]
        rows_by_domain[query.domain] = _read_rows(result, columns, query.period)

    base = Domain.MARKETING if Domain.MARKETING in rows_by_domain else Domain.SALES
    campaigns = {campaign_id for campaign_id, _ in rows_by_domain[base]}

    def total_of(name: str) -> Decimal:
        domain = next(iter(METRIC_REGISTRY[name].domains))
        return sum(
            (values[name] for campaign_id, values in rows_by_domain[domain] if campaign_id in campaigns), Decimal(0)
        )

    total_value = None
    if scope == "total" and campaigns:
        if metric in RAW_METRICS:
            total_value = total_of(metric)
        else:
            numerator, denominator = inputs
            spend = total_of(denominator)
            if spend != 0:
                total_value = (total_of(numerator) / spend).quantize(ROAS_QUANTUM, rounding=ROUND_HALF_UP)

    return MetricReportInput(
        metric=metric,
        period=plan.queries[0].period,
        scope=scope,
        coverage=_coverage(METRIC_REGISTRY[metric].domains),
        campaign_count=len(campaigns),
        total_value=total_value,
        source_query_ids=query_ids,
    )
