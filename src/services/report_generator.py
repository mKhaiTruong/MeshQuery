"""Generate a UC03 draft from reconciled evidence supplied by C."""

from collections import Counter
from math import isfinite
from uuid import uuid4

from src.agents.query_registry import Domain
from src.models.schemas import DraftReport, EvidenceBundle, EvidenceRow, OperationType, QueryPlan, Threshold
from src.services.metric_evidence import MetricEvidenceError, left_out_sales
from src.services.metric_report import left_out_sentence, shown_roas
from src.services.report_grounding import validate_report_grounding

RAW_COLUMNS = {
    Domain.MARKETING: {"period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"},
    Domain.SALES: {"period", "campaign_id", "reconciled_revenue"},
}


class InvalidEvidenceError(ValueError):
    """The evidence cannot safely be handed to Gate 2."""


def _validate_evidence(plan: QueryPlan, evidence: EvidenceBundle) -> list[str]:
    if evidence.plan_revision != plan.revision:
        raise InvalidEvidenceError("Evidence revision does not match the plan")
    if evidence.checks.grain != "pass":
        raise InvalidEvidenceError("Evidence failed the grain check")
    operations = {operation.op for operation in plan.operations}
    if OperationType.FLAG_ROAS_GAP not in operations or set(plan.domains) != {Domain.MARKETING, Domain.SALES}:
        raise InvalidEvidenceError("The UC03 generator requires a two-domain flag_roas_gap plan")

    queries = {(query.query_id, query.domain): query.period for query in plan.queries}
    results = Counter((result.query_id, result.domain) for result in evidence.domain_results)
    if len(queries) != len(plan.queries) or results != Counter(queries.keys()):
        raise InvalidEvidenceError("Evidence query_id/domain pairs do not match the plan")

    periods = sorted(set(queries.values()))
    marketing_keys = set()
    for result in evidence.domain_results:
        period = queries[result.query_id, result.domain]
        columns = set(result.columns)
        if result.status != "ok" or not RAW_COLUMNS[result.domain] <= columns or len(columns) != len(result.columns):
            raise InvalidEvidenceError("Raw evidence has invalid columns or a source error")
        period_index = result.columns.index("period")
        campaign_index = result.columns.index("campaign_id")
        keys = set()
        for values in result.rows:
            if len(values) != len(result.columns):
                raise InvalidEvidenceError("Raw evidence row size does not match its columns")
            campaign = values[campaign_index]
            if (
                values[period_index] != period
                or not isinstance(campaign, str)
                or not campaign.strip()
                or not campaign.isprintable()
            ):
                raise InvalidEvidenceError("Raw evidence contains an invalid period or campaign_id")
            key = (period, campaign)
            if key in keys:
                raise InvalidEvidenceError("Duplicate raw evidence key")
            keys.add(key)
        if result.domain == Domain.MARKETING:
            marketing_keys.update(keys)

    row_keys = {(row.period, row.campaign_id) for row in evidence.rows}
    if len(row_keys) != len(evidence.rows):
        raise InvalidEvidenceError("Duplicate reconciled evidence key")
    # UC03 produces one output per Marketing key, including campaigns with zero spend.
    if row_keys != marketing_keys:
        raise InvalidEvidenceError("Reconciled evidence does not cover exactly the Marketing keys")

    spend_counts = Counter()
    for row in evidence.rows:
        _validate_row(row, plan.params.currency)
        if row.ad_spend > 0:
            spend_counts[row.period] += 1

    thresholds = evidence.thresholds or {}
    if thresholds.keys() - set(periods) or spend_counts.keys() - thresholds.keys():
        raise InvalidEvidenceError("Threshold periods do not match UC03 evidence")
    for period, threshold in thresholds.items():
        if (
            not isfinite(threshold.reported_roas_median)
            or threshold.low_ratio != plan.params.low_ratio
            or threshold.campaigns_with_spend != spend_counts[period]
        ):
            raise InvalidEvidenceError(f"Invalid threshold metadata for {period}")

    _validate_comparisons(plan, evidence, row_keys)
    return periods


def _validate_row(row: EvidenceRow, currency: str) -> None:
    amounts = (row.ad_spend, row.attributed_revenue, row.reconciled_revenue)
    roas = (row.reported_roas, row.reconciled_roas)
    flags = (row.reported_high, row.reconciled_low, row.flagged)
    if (
        row.currency != currency
        or not row.campaign_name.strip()
        or not row.campaign_name.isprintable()
        or not row.channel.strip()
    ):
        raise InvalidEvidenceError("Missing campaign metadata or mismatched currency")
    if not all(map(isfinite, amounts)) or row.ad_spend < 0:
        raise InvalidEvidenceError("Invalid UC03 amounts")
    if row.ad_spend == 0:
        if roas != (None, None) or flags != (False, False, False):
            raise InvalidEvidenceError("Zero spend requires null ROAS and false flags")
        return
    if any(value is None or not isfinite(value) for value in roas) or None in flags:
        raise InvalidEvidenceError("Missing or invalid UC03 ROAS or flags")
    if row.flagged != (row.reported_high and row.reconciled_low):
        raise InvalidEvidenceError("UC03 flags are inconsistent")


def _validate_comparisons(plan: QueryPlan, evidence: EvidenceBundle, row_keys: set[tuple[str, str]]) -> None:
    operation = next((op for op in plan.operations if op.op == OperationType.COMPARE_PERIOD), None)
    comparisons = evidence.comparisons
    if operation is None:
        if comparisons is not None:
            raise InvalidEvidenceError("Comparisons supplied without compare_period")
        return
    if comparisons is None:
        raise InvalidEvidenceError("Missing comparison evidence")

    base = operation.args.get("base")
    target = operation.args.get("target")
    metrics = operation.args.get("metrics")
    periods = {query.period for query in plan.queries}
    if base not in periods or target not in periods or base == target or not metrics:
        raise InvalidEvidenceError("Invalid compare_period arguments")
    campaigns = {campaign for _, campaign in row_keys}
    comparison_keys = {(item.campaign_id, item.metric) for item in comparisons}
    if len(comparison_keys) != len(comparisons):
        raise InvalidEvidenceError("Duplicate comparison campaign/metric pair")
    for item in comparisons:
        if item.campaign_id not in campaigns or item.metric not in metrics:
            raise InvalidEvidenceError("Comparison campaign or metric does not match the evidence")
        if (item.base_period, item.target_period) != (base, target):
            raise InvalidEvidenceError("Comparison periods do not match the plan")
        values = (item.base_value, item.target_value, item.diff)
        if any(value is not None and not isfinite(value) for value in values):
            raise InvalidEvidenceError("Invalid comparison values")
        if (item.diff is None) != (item.base_value is None or item.target_value is None):
            raise InvalidEvidenceError("Incomplete comparison values")


def _campaign_line(row: EvidenceRow, *, plain: bool = False) -> str:
    reported = "ROAS nền tảng báo cáo" if plain else "Reported ROAS"
    reconciled = "ROAS sau đối soát" if plain else "Reconciled ROAS"
    return (
        f"- {row.campaign_name} ({row.campaign_id}): {reported} {shown_roas(row.reported_roas)}, "
        f"{reconciled} {shown_roas(row.reconciled_roas)}."
    )


def _widest_line(evidence: EvidenceBundle, period: str, *, plain: bool = False) -> list[str]:
    """One line for the campaign with the widest gap when the flag rule leaves it out, else nothing.

    The flag asks for a Reported ROAS at or above the median. In 10/2026 FB Prospecting (5.0 reported, 0 reconciled, median 5.5) was
    the worst case, sat in the table without a flag, and the text only named a smaller gap.
    """
    rows = [row for row in evidence.rows if row.period == period and row.reconciled_low and None not in (row.reported_roas, row.reconciled_roas)]
    if not rows:
        return []
    widest = min(rows, key=lambda row: (row.reconciled_roas - row.reported_roas, not row.flagged, row.campaign_id))
    if widest.flagged:
        return []
    reported = "ROAS nền tảng báo cáo" if plain else "Reported ROAS"
    return [f"{_campaign_line(widest, plain=plain)} Chênh lớn nhất, nhưng không đánh cờ vì {reported} dưới trung vị."]


def _left_out_line(evidence: EvidenceBundle, period: str, plan: QueryPlan | None) -> list[str]:
    """One line for the Sales revenue the period's ROAS does not count, else nothing. Only the plan knows whether channels were filtered."""
    if plan is None:
        return []
    try:
        left_out = left_out_sales(plan, evidence.domain_results, [{period}])
    except MetricEvidenceError as exc:
        raise InvalidEvidenceError(str(exc)) from exc
    return [left_out_sentence(left_out)] if left_out else []


def _threshold_line(threshold: Threshold) -> str:
    return (
        "Đánh cờ khi Reported ROAS từ trung vị "
        f"{shown_roas(threshold.reported_roas_median)} trở lên và Reconciled ROAS "
        f"nhỏ hơn {threshold.low_ratio} × Reported ROAS."
    )


def _summary_lines(evidence: EvidenceBundle, periods: list[str], plan: QueryPlan) -> list[str]:
    flagged = sorted((row for row in evidence.rows if row.flagged is True), key=lambda row: row.campaign_id)
    lines = []
    for period in periods:
        lines.append(f"Kỳ {period}:")
        threshold = (evidence.thresholds or {}).get(period)
        if threshold and threshold.campaigns_with_spend:
            lines.append(_threshold_line(threshold))
        campaigns = [_campaign_line(row) for row in flagged if row.period == period]
        lines.extend(campaigns or ["Không có campaign thỏa tiêu chí UC03."])
        lines.extend(_widest_line(evidence, period))
        lines.extend(_left_out_line(evidence, period, plan))
    return lines


def _render_summary(evidence: EvidenceBundle, periods: list[str], plan: QueryPlan) -> str:
    return "\n".join(_summary_lines(evidence, periods, plan))


def build_draft(plan: QueryPlan, evidence: EvidenceBundle) -> DraftReport:
    """Preserve reconciled evidence and summarize the supplied UC03 flags and KPIs.

    Args:
        plan: The UC03 query plan used to collect the evidence.
        evidence: Reconciled rows, raw domain results, and supporting metadata.

    Returns:
        A draft with a rendered summary and a copy of the evidence.

    Raises:
        InvalidEvidenceError: The evidence or its relationship to the plan is invalid.
    """
    periods = _validate_evidence(plan, evidence)
    if evidence.checks.number == "fail":
        raise InvalidEvidenceError("Evidence failed the Number Check")
    summary = _render_summary(evidence, periods, plan)
    snapshot = evidence.model_copy(deep=True)
    candidate = DraftReport(
        report_id=f"rp_{uuid4().hex[:12]}",
        summary_text=summary,
        evidence=snapshot,
    )
    # The independent grounding validator checks each numeric claim against the
    # evidence snapshot. Never mark a draft pass merely because it was rendered.
    grounding = validate_report_grounding(candidate, evidence, plan=plan)
    evidence.checks.number = "pass" if grounding.passed else "fail"
    snapshot.checks.number = evidence.checks.number
    return DraftReport(
        report_id=candidate.report_id,
        summary_text=summary if grounding.passed else None,
        evidence=snapshot,
    )
