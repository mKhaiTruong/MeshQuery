"""A's deterministic writer and grounding check for trend_analysis reports.

    render_trend_summary     TrendTable → fixed Vietnamese text, one series per line (no LLM)
    validate_trend_summary   Gate 2: an edited summary must equal the rendered text

The text only lists values in period order ("100 → 120 → – → 90 VND"). It never says
whether a series goes up or down: that reading is left to the Analyst / Manager.
"""

from decimal import Decimal

from src.models.schemas import TrendTable
from src.services.metric_report import METRIC_LABELS, format_value
from src.services.rank_report import UNIT_LABELS, campaign_label
from src.services.report_grounding import GroundingResult

MISSING = "–"  # en dash: kỳ không có giá trị (không có dòng, hoặc ROAS spend = 0)


def _series(values: list[Decimal | None], unit: str) -> str:
    """Join one series in period order, e.g. "100 → – → 90 VND"."""
    return " → ".join(MISSING if value is None else format_value(value, unit) for value in values) + f" {unit}"


def render_trend_summary(table: TrendTable) -> str:
    """Render the trend summary from build_trend_table.

    Args:
        table: Trend table; rows sorted by campaign_id, values in `periods` order.

    Returns:
        A header with the periods, a "Tổng" line, then one line per campaign.
        Example: "Chi phí quảng cáo các kỳ 2026-08 → 2026-09 → 2026-10:\\n"
        "- Tổng: 300 → 320 → 250 VND\\n- FB A (fb_1): 100 → – → 90 VND"
    """
    label = METRIC_LABELS[table.metric]
    header = f"{label} các kỳ {' → '.join(table.periods)}"
    if not table.rows:
        return f"{header}: không có dữ liệu."
    unit = UNIT_LABELS[table.unit]
    lines = [f"{header}:", f"- Tổng: {_series(table.totals, unit)}"]
    lines += [f"- {campaign_label(row)}: {_series(row.values, unit)}" for row in table.rows]
    return "\n".join(lines)


def validate_trend_summary(summary: str, table: TrendTable) -> GroundingResult:
    """Check that an edited trend summary is exactly the rendered text (outer whitespace ignored).

    Returns:
        GroundingResult(True) on a match, otherwise a failed result with code
        "unsupported_claim".
    """
    if summary.strip() == render_trend_summary(table):
        return GroundingResult(True)
    return GroundingResult(False, "unsupported_claim", "Trend summary does not match its evidence.")
