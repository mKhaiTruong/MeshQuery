"""A's deterministic writer and grounding check for trend_analysis reports.

    render_trend_summary     TrendTable → fixed Vietnamese text, one series per line (no LLM)
    validate_trend_summary   Gate 2: an edited summary must equal the rendered text

The text only lists values in period order ("100 → 120 → 90 VND"); a period without a value says why
in words ("không chạy → 90 VND"): a bare dash read like broken data (Khuê, 2026-12-23). It never says
whether a series goes up or down: that reading is left to the Analyst / Manager.
"""

from collections.abc import Sequence
from decimal import Decimal

from src.models.schemas import DomainResult, QueryPlan, TrendTable
from src.services.metric_evidence import RATIO_METRICS, left_out_sales
from src.services.metric_report import LEFT_OUT_REASON, METRIC_LABELS, LeftOut, format_value, left_out_names
from src.services.rank_report import UNIT_LABELS, campaign_labels
from src.services.report_grounding import GroundingResult

LONG_SERIES = 4  # nhiều kỳ hơn thế này thì gọi tên kỳ cạnh từng số
NO_SPEND = "không chi tiền"  # ROAS: không có dòng Marketing hoặc spend = 0, cả 2 đều là không chi đồng nào
NOT_RUNNING = "không chạy"  # chi phí / doanh thu quy gán: campaign không có dòng Marketing ở kỳ đó
NOTHING_LEFT_OUT = "không có"  # kỳ mà mọi doanh thu đều đã nằm trong ROAS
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


def _named_series(periods: list[str], values: list[Decimal | None], unit: str, missing: str) -> str:
    """List only the periods that have a value, each with its name: "2026-W41: 400 → 2026-W45: 450 VND; các kỳ khác không chạy"."""
    found = [(period, value) for period, value in zip(periods, values) if value is not None]
    if not found:
        return missing
    text = " → ".join(f"{period}: {format_value(value, unit)}" for period, value in found)
    return f"{text} {unit}{f'; các kỳ khác {missing}' if len(found) < len(values) else ''}"


def _sum_line(table: TrendTable, unit: str) -> list[str]:
    """Add the whole range up ("- Cộng 4 tháng: 3.475.000.000 VND"); ROAS and an empty range have no sum."""
    known = [value for value in table.totals if value is not None]
    if table.metric in RATIO_METRICS or not known or len(table.periods) < 2:
        return []
    word = "tuần" if "W" in table.periods[0] else "tháng"
    return [f"- Cộng {len(table.periods)} {word}: {format_value(sum(known), unit)} {unit}"]


def render_trend_summary(table: TrendTable, *, add_up: bool, left_out: LeftOut | None) -> str:
    """Render the trend summary from build_trend_table.

    Args:
        table: Trend table; rows sorted by campaign_id, values in `periods` order.
        add_up: Also give the sum of the whole range, for money metrics. False for a comparison: its two periods may lie
            far apart, and their sum answers nothing. No default, so that every caller has to decide.
        left_out: Revenue the Reconciled ROAS does not count, one amount per period (see left_out_of).

    Returns:
        A header with the periods, a "Tổng" line, the sum of the range, one line per campaign, then the revenue left out.
        Example: "Chi phí quảng cáo các kỳ 2026-08 → 2026-09 → 2026-10:\\n"
        "- Tổng: 300 → 320 → 250 VND\\n- Cộng 3 tháng: 870 VND\\n- FB A: 100 → không chạy → 90 VND"
        Over LONG_SERIES periods nobody can count positions any more: the header gives the first and last
        period and every value carries its own period.
    """
    label = METRIC_LABELS[table.metric]
    long = len(table.periods) > LONG_SERIES
    header = f"{label} các kỳ {f'{table.periods[0]} đến {table.periods[-1]}' if long else ' → '.join(table.periods)}"
    note = []
    if left_out:
        missed = list(left_out.values)
        amounts = _named_series(table.periods, missed, "VND", NOTHING_LEFT_OUT) if long else _series(missed, "VND", NOTHING_LEFT_OUT)
        note = [f"- Chưa tính doanh thu {LEFT_OUT_REASON} ({left_out_names(left_out)}): {amounts}"]
    if not table.rows:
        return "\n".join([f"{header}: không có dữ liệu.", *note])
    unit = UNIT_LABELS[table.unit]

    def series(values: list[Decimal | None], missing: str) -> str:
        return _named_series(table.periods, values, unit, missing) if long else _series(values, unit, missing)

    lines = [f"{header}:", f"- Tổng: {series(table.totals, NO_SPEND if table.metric in RATIO_METRICS else NO_DATA)}"]
    lines += _sum_line(table, unit) if add_up else []
    lines += [
        f"- {name}: {series(row.values, _missing(table.metric))}"
        for name, row in zip(campaign_labels(table.rows), table.rows)
    ]
    return "\n".join([*lines, *note])


def left_out_of(table: TrendTable, plan: QueryPlan, domain_results: Sequence[DomainResult]) -> LeftOut | None:
    """Return what the table's Reconciled ROAS leaves out per period; None for any other metric."""
    return left_out_sales(plan, domain_results, [{period} for period in table.periods]) if table.metric == "reconciled_roas" else None


def validate_trend_summary(summary: str, table: TrendTable, *, add_up: bool, left_out: LeftOut | None) -> GroundingResult:
    """Check that an edited trend summary is exactly the rendered text (outer whitespace ignored).

    The line about revenue left out may be missing (drafts from before 2026-12-27, or the Analyst drops it), never different.

    Returns:
        GroundingResult(True) on a match, otherwise a failed result with code
        "unsupported_claim".
    """
    if summary.strip() in {render_trend_summary(table, add_up=add_up, left_out=note) for note in (left_out, None)}:
        return GroundingResult(True)
    return GroundingResult(False, "unsupported_claim", "Trend summary does not match its evidence.")
