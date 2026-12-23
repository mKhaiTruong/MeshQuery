"""A's deterministic writer and grounding check for trend_analysis reports.

    render_trend_summary     TrendTable → fixed Vietnamese text, one series per line (no LLM)
    validate_trend_summary   Gate 2: an edited summary must equal the rendered text

The text only lists values in period order ("100 → 120 → 90 VND"); a period without a value says why
in words ("không chạy → 90 VND"): a bare dash read like broken data (Khuê, 2026-12-23). It never says
whether a series goes up or down: that reading is left to the Analyst / Manager.
"""

from decimal import Decimal

from src.models.schemas import TrendTable
from src.services.metric_evidence import RATIO_METRICS
from src.services.metric_report import METRIC_LABELS, format_value
from src.services.rank_report import UNIT_LABELS, campaign_labels
from src.services.report_grounding import GroundingResult

NO_SPEND = "không chi tiền"  # ROAS: không có dòng Marketing hoặc spend = 0, cả 2 đều là không chi đồng nào
NOT_RUNNING = "không chạy"  # chi phí / doanh thu quy gán: campaign không có dòng Marketing ở kỳ đó
NO_DATA = "không có số liệu"  # doanh thu đối soát (có thể chỉ hỏi Sales), hoặc cả kỳ trống


def _missing(metric: str) -> str:
    """Say why one campaign has no value in a period."""
    if metric in RATIO_METRICS:
        return NO_SPEND
    return NO_DATA if metric == "reconciled_revenue" else NOT_RUNNING


def _series(values: list[Decimal | None], unit: str, missing: str) -> str:
    """Join one series in period order; the unit follows the last number, e.g. "100 → 90 VND → không chạy"."""
    last = max((index for index, value in enumerate(values) if value is not None), default=None)
    return " → ".join(
        missing if value is None else format_value(value, unit) + (f" {unit}" if index == last else "")
        for index, value in enumerate(values)
    )


def render_trend_summary(table: TrendTable) -> str:
    """Render the trend summary from build_trend_table.

    Args:
        table: Trend table; rows sorted by campaign_id, values in `periods` order.

    Returns:
        A header with the periods, a "Tổng" line, then one line per campaign.
        Example: "Chi phí quảng cáo các kỳ 2026-08 → 2026-09 → 2026-10:\\n"
        "- Tổng: 300 → 320 → 250 VND\\n- FB A: 100 → không chạy → 90 VND"
    """
    label = METRIC_LABELS[table.metric]
    header = f"{label} các kỳ {' → '.join(table.periods)}"
    if not table.rows:
        return f"{header}: không có dữ liệu."
    unit = UNIT_LABELS[table.unit]
    lines = [f"{header}:", f"- Tổng: {_series(table.totals, unit, NO_SPEND if table.metric in RATIO_METRICS else NO_DATA)}"]
    lines += [
        f"- {name}: {_series(row.values, unit, _missing(table.metric))}"
        for name, row in zip(campaign_labels(table.rows), table.rows)
    ]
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
