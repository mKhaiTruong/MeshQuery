"""A's deterministic writer and grounding check for filter_metric reports.

    render_filter_summary     filtered MetricTable + threshold → fixed Vietnamese text (no LLM)
    validate_filter_summary   Gate 2: an edited summary must equal the rendered text

Like query_metric and rank_metric, every number in the text comes from the filtered
table or the plan's threshold, so the only valid edit is the exact rendered text.
"""

from decimal import Decimal

from src.models.schemas import MetricTable
from src.services.metric_report import METRIC_LABELS, format_value
from src.services.rank_report import ROW_WORDS, UNIT_LABELS, campaign_labels
from src.services.report_grounding import GroundingResult

# {v} = ngưỡng kèm đơn vị, vd "150 VND" / "2.5 lần".
CONDITION_TEMPLATES = {
    "gt": "lớn hơn {v}",
    "gte": "từ {v} trở lên",
    "lt": "nhỏ hơn {v}",
    "lte": "không quá {v}",
    "eq": "bằng {v}",
}


def render_filter_summary(table: MetricTable, *, operator: str, threshold: Decimal) -> str:
    """Render the filter summary from a table already filtered and sorted by build_filter_table.

    Args:
        table: Filtered table; rows meet the threshold, highest value first.
        operator: Plan operator, one of CONDITION_TEMPLATES.
        threshold: Plan threshold, already parsed from its Decimal string.

    Returns:
        A header with the condition and match count, then one line per campaign.
        Example: "Chi phí quảng cáo kỳ 2026-10, 2 chiến dịch có giá trị từ 150 VND trở lên:\\n"
        "- FB A: 300 VND\\n- TT C: 200 VND"
    """
    label, word = METRIC_LABELS[table.metric], ROW_WORDS[table.group]
    unit = UNIT_LABELS[table.unit]
    condition = CONDITION_TEMPLATES[operator].format(v=f"{format_value(threshold, unit, exact=True)} {unit}")
    if not table.rows:
        return f"{label} kỳ {table.period}: không có {word} nào có giá trị {condition}."
    lines = [f"{label} kỳ {table.period}, {len(table.rows)} {word} có giá trị {condition}:"]
    lines += [
        f"- {name}: {format_value(row.value, unit)} {unit}" for name, row in zip(campaign_labels(table.rows), table.rows)
    ]
    return "\n".join(lines)


def validate_filter_summary(
    summary: str, table: MetricTable, *, operator: str, threshold: Decimal
) -> GroundingResult:
    """Check that an edited filter summary is exactly the rendered text (outer whitespace ignored).

    Returns:
        GroundingResult(True) on a match, otherwise a failed result with code
        "unsupported_claim".
    """
    if summary.strip() == render_filter_summary(table, operator=operator, threshold=threshold):
        return GroundingResult(True)
    return GroundingResult(False, "unsupported_claim", "Filter summary does not match its evidence.")
