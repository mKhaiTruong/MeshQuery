"""A's deterministic writer and grounding check for rank_metric reports.

    render_rank_summary     ranked MetricTable → fixed Vietnamese text (no LLM)
    validate_rank_summary   Gate 2: an edited summary must equal the rendered text

Like the query_metric writer, every number in the text comes from the ranked table,
so the only valid edit is the exact rendered text.
"""

import re
from collections import Counter
from collections.abc import Sequence
from typing import Literal

from src.agents.question_aliases import CHANNEL_DISPLAY
from src.models.schemas import MetricRow, MetricTable, TrendRow
from src.services.metric_report import METRIC_LABELS, format_value
from src.services.report_grounding import GroundingResult

RankDirection = Literal["asc", "desc"]
_DIRECTION_LABELS = {"desc": "cao nhất", "asc": "thấp nhất"}
_ORDER_LABELS = {"desc": "từ cao xuống thấp", "asc": "từ thấp lên cao"}
ROW_WORDS = {"campaign": "chiến dịch", "channel": "kênh"}  # 1 dòng của bảng là gì
_SUM_LINE = re.compile(r"tổng|cộng \d+ (?:tháng|tuần)", re.IGNORECASE)  # đầu dòng do trend_report tự viết
UNIT_LABELS = {"VND": "VND", "ratio": "lần"}


def campaign_labels(rows: Sequence[MetricRow | TrendRow]) -> list[str]:
    """Return one label per row: the campaign name, the id when Marketing gave no name.

    A name shared by several rows keeps its id ("Sale (fb_1)"), so no two lines look the same. So does a campaign
    called "Tổng" or "Cộng 2 tháng": its line would read as a sum of the report.
    """
    names = Counter(row.campaign_name or row.campaign_id for row in rows)
    return [
        name if names[name] == 1 and not _SUM_LINE.fullmatch(name) else f"{name} ({row.campaign_id})"
        for row in rows for name in [row.campaign_name or row.campaign_id]
    ]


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
        "1. GG Search: 200 VND\\n2. FB Q4: 1.200.100 VND"
    """
    label, word = METRIC_LABELS[table.metric], ROW_WORDS[table.group]
    if not table.rows:
        return f"{label} kỳ {table.period}: không có {word} nào có giá trị để xếp hạng."
    unit = UNIT_LABELS[table.unit]
    everyone = table.group == "channel" and limit >= len(CHANNEL_DISPLAY)  # "kênh nào … nhất": xếp hết các kênh
    asked = f"các kênh {_ORDER_LABELS[direction]}" if everyone else f"{limit} {word} {_DIRECTION_LABELS[direction]}"
    lines = [f"{label} kỳ {table.period}, {asked}:"]
    lines += [
        f"{rank}. {name}: {format_value(row.value, unit)} {unit}"
        for rank, (name, row) in enumerate(zip(campaign_labels(table.rows), table.rows), 1)
    ]
    if len(table.rows) < limit and not everyone:
        lines.append(f"Chỉ {len(table.rows)} {word} có giá trị để xếp hạng.")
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
