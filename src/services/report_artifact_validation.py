"""Validate report artifacts against the approved plan and raw query results."""

from decimal import DecimalException

from src.agents.query_registry import Domain
from src.models.schemas import EvidenceBundle, OperationType, QueryPlan
from src.services.metric_evidence import (
    _read_rows,
    build_filter_table,
    build_metric_table,
    build_rank_table,
    build_trend_table,
    metric_operation,
    same_metric_table,
)
from src.services.reconciliation import rebuild_reconciled_artifacts
from src.services.report_grounding import GroundingResult

METRIC_REPORT_OPS = frozenset({
    OperationType.QUERY_METRIC, OperationType.RANK_METRIC, OperationType.FILTER_METRIC, OperationType.TREND_ANALYSIS,
})

def report_operation(plan: QueryPlan) -> OperationType | None:
    last = plan.operations[-1].op if plan.operations else None
    if last in METRIC_REPORT_OPS:
        return last
    if any(operation.op == OperationType.FLAG_ROAS_GAP for operation in plan.operations):
        return OperationType.FLAG_ROAS_GAP
    return last


_FIELDS = ("metric_table", "trend_table", "rows", "comparisons", "thresholds")


def validate_artifacts(plan: QueryPlan, evidence: EvidenceBundle) -> GroundingResult:
    """Recompute the required artifacts independently of the draft and summary builders."""
    operation = report_operation(plan)
    results = evidence.domain_results
    expected = dict.fromkeys(_FIELDS)
    expected["rows"] = []
    try:
        _validate_source_scope(plan, evidence)
        if operation == OperationType.QUERY_METRIC:
            expected["metric_table"] = build_metric_table(plan, results)
        elif operation == OperationType.RANK_METRIC:
            expected["metric_table"] = build_rank_table(plan, results)
        elif operation == OperationType.FILTER_METRIC:
            expected["metric_table"] = build_filter_table(plan, results)
        elif operation in {OperationType.TREND_ANALYSIS, OperationType.COMPARE_PERIOD} and (
            metric_operation(plan).op == OperationType.TREND_ANALYSIS
        ):
            expected["trend_table"] = build_trend_table(plan, results)
        elif operation == OperationType.FLAG_ROAS_GAP or (
            operation == OperationType.COMPARE_PERIOD and set(plan.domains) == {Domain.MARKETING, Domain.SALES}
        ):
            rebuilt = rebuild_reconciled_artifacts(plan, results)
            expected.update(rows=rebuilt.rows, comparisons=rebuilt.comparisons, thresholds=rebuilt.thresholds)
    except (ValueError, TypeError, KeyError, DecimalException, OverflowError):
        return GroundingResult(False, "invalid_evidence", "Cannot rebuild report artifacts from the source results.")

    for field, value in expected.items():
        actual = getattr(evidence, field)
        if not (same_metric_table(actual, value) if field == "metric_table" else actual == value):
            return GroundingResult(False, "evidence_mismatch", f"Report artifact {field} does not match the source results.")
    return GroundingResult(True)


def _validate_source_scope(plan: QueryPlan, evidence: EvidenceBundle) -> None:
    periods = {query.query_id: query.period for query in plan.queries}
    for operation in plan.operations:
        if operation.op == OperationType.COMPARE_PERIOD:
            base, target = operation.args.get("base"), operation.args.get("target")
            if base == target or {base, target} != set(periods.values()):
                raise ValueError("comparison periods outside plan scope")
    allowed = set(plan.params.channels or ())
    excluded = set(plan.params.exclude_channels or ())
    domain_periods = set()
    for result in evidence.domain_results:
        period = periods[result.query_id]
        key = (result.domain, period)
        if len(set(result.columns)) != len(result.columns) or key in domain_periods:
            raise ValueError("duplicate source columns or domain period")
        domain_periods.add(key)
        _read_rows(result, (), period)
        if result.domain != Domain.MARKETING or not result.rows or not (allowed or excluded):
            continue
        channel_index = result.columns.index("channel")
        for row in result.rows:
            channel = row[channel_index]
            if not isinstance(channel, str) or not channel.strip() or (allowed and channel not in allowed) or channel in excluded:
                raise ValueError("source channel outside plan scope")
