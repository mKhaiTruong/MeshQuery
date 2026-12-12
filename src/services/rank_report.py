"""A's deterministic writer and grounding check for rank_metric reports.

    render_rank_summary     ranked MetricTable → fixed Vietnamese text (no LLM)
    validate_rank_summary   Gate 2: an edited summary must equal the rendered text

Like the query_metric writer, every number in the text comes from the ranked table,
so the only valid edit is the exact rendered text.
"""

from typing import Literal

from src.models.schemas import MetricRow, MetricTable, TrendRow
from src.services.metric_report import METRIC_LABELS, format_value
from src.services.report_grounding import GroundingResult

RankDirection = Literal["asc", "desc"]
_DIRECTION_LABELS = {"desc": "cao nhất", "asc": "thấp nhất"}
UNIT_LABELS = {"VND": "VND", "ratio": "lần"}


def campaign_label(row: MetricRow | TrendRow) -> str:
    """Return the campaign label: name with id when Marketing gave a name, otherwise the id."""
    return f"{row.campaign_name} ({row.campaign_id})" if row.campaign_name else row.campaign_id


def render_rank_summary(table: MetricTable, *, limit: int, direction: RankDirection) -> str:
    """Render the rank summary from a table already sorted and cut by build_rank_table.

    Args:
        table: Ranked table; rows are in rank order and all have a value.
        limit: Number of campaigns the plan asked for.
        direction: "desc" for highest first, "asc" for lowest first.

    Returns:
        One header line and one numbered line per campaign, plus a note when
        fewer than `limit` campaigns have a value. Example:
        "Chi phí quảng cáo kỳ 2026-10, 2 chiến dịch cao nhất:\\n"
        "1. GG Search (gg_2031): 200 VND\\n2. FB Q4 (fb_1024): 1.200.100 VND"
    """
    label = METRIC_LABELS[table.metric]
    if not table.rows:
        return f"{label} kỳ {table.period}: không có chiến dịch nào có giá trị để xếp hạng."
    unit = UNIT_LABELS[table.unit]
    lines = [f"{label} kỳ {table.period}, {limit} chiến dịch {_DIRECTION_LABELS[direction]}:"]
    lines += [f"{rank}. {campaign_label(row)}: {format_value(row.value, unit)} {unit}" for rank, row in enumerate(table.rows, 1)]
    if len(table.rows) < limit:
        lines.append(f"Chỉ {len(table.rows)} chiến dịch có giá trị để xếp hạng.")
    return "\n".join(lines)


def validate_rank_summary(
    summary: str, table: MetricTable, *, limit: int, direction: RankDirection
) -> GroundingResult:
    """Check that an edited rank summary is exactly the rendered text (outer whitespace ignored).

    Returns:
        GroundingResult(True) on a match, otherwise a failed result with code
        "unsupported_claim".
    """
    if summary.strip() == render_rank_summary(table, limit=limit, direction=direction):
        return GroundingResult(True)
    return GroundingResult(False, "unsupported_claim", "Rank summary does not match its evidence.")
