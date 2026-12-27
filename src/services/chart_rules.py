"""Pure chart eligibility rules from PR #148 (8c223011), docs/chart-rules.md sections 3–8.

Only IDs and display metadata leave this module. Values remain in the existing report;
no SQL, reconciliation, aggregation or frontend drawing is performed here.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from math import floor, isfinite

from src.models.schemas import (
    ChartIntent,
    ChartKind,
    DraftReport,
    EvidenceBundle,
    EvidenceRow,
    MetricTable,
    PublishedReport,
    TrendTable,
)

MIN_CATEGORIES = 2
MAX_CATEGORIES = 10
LINE_MIN_POINTS = 3
LINE_MAX_SERIES = 6
DONUT_MAX_SLICES = 5
HISTOGRAM_MIN_VALUES = 6
HISTOGRAM_MAX_BINS = 6
ADDITIVE_METRICS = frozenset({"ad_spend", "attributed_revenue", "reconciled_revenue"})
# ROAS = revenue / spend, so a change in ROAS is explained by the change of these two amounts.
ROAS_METRICS = frozenset({"reported_roas", "reconciled_roas"})

_LABELS = {
    "ad_spend": "Chi phí quảng cáo",
    "attributed_revenue": "Doanh thu nền tảng",
    "reconciled_revenue": "Doanh thu đối soát",
    "reported_roas": "Reported ROAS",
    "reconciled_roas": "Reconciled ROAS",
}
_PREFERENCES: dict[ChartIntent, tuple[ChartKind, ...]] = {
    "single_value": ("kpi", "table"),
    "ranking": ("hbar", "hbar_grouped", "diverging_bar", "column", "table"),
    "comparison": ("column_grouped", "hbar_grouped", "hbar", "column", "table"),
    "change_over_time": ("line", "column", "column_grouped", "table"),
    "part_to_whole": ("donut", "hbar", "table"),
    "distribution": ("histogram", "hbar", "table"),
    "correlation": ("column_grouped", "table"),  # scatter is not offered until the FE supports it
    "deviation": ("diverging_bar", "hbar_grouped", "column_grouped", "table"),
    "lookup": ("table",),
}


@dataclass(frozen=True)
class AllowedChart:
    id: str
    kind: ChartKind
    intents: tuple[ChartIntent, ...]
    title: str
    truncated: int = 0

    def prompt_metadata(self) -> dict:
        """The allowlist sent to the LLM deliberately omits counts and query values."""
        return {"id": self.id, "kind": self.kind, "intents": self.intents, "title": self.title}


def _option(
    chart_id: str, kind: ChartKind, intents: tuple[ChartIntent, ...], title: str, count: int = 0,
    *, limit: int = MAX_CATEGORIES,
) -> AllowedChart:
    return AllowedChart(chart_id, kind, intents, title, max(0, count - limit))


def _number(value: float | Decimal | None) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if isfinite(number) else None


def _channel_charts(items: list[tuple[str | None, float]], metric: str) -> list[AllowedChart]:
    if metric not in ADDITIVE_METRICS:
        return []
    items = [(channel, value) for channel, value in items if value != 0]
    totals: dict[str, float] = defaultdict(float)
    for channel, value in items:
        totals[channel if channel is not None else "Không rõ kênh"] += value
    count = len(totals)
    if count < MIN_CATEGORIES or count == len(items) or not all(isfinite(value) for value in totals.values()):
        return []
    title = f"{_LABELS.get(metric, metric)} theo kênh"
    charts = []
    if count <= DONUT_MAX_SLICES and all(isfinite(value) and value > 0 for value in totals.values()):
        charts.append(_option(f"{metric}_by_channel:donut", "donut", ("part_to_whole",), title))
    charts.append(_option(f"{metric}_by_channel:hbar", "hbar", ("part_to_whole",), title, count))
    return charts


def _has_histogram(values: list[float]) -> bool:
    if len(values) < HISTOGRAM_MIN_VALUES:
        return False
    low, high = min(values), max(values)
    if low == high:
        return False

    def bins(step: float) -> int | None:
        bounds = (low / step, high / step)
        if not all(isfinite(value) for value in bounds):
            return None
        return floor(bounds[1] + 1e-9) - floor(bounds[0] + 1e-9) + 1

    for step in (0.5, 1, 2, 5, 10, 20, 50, 100):
        count = bins(step)
        if count is not None and count <= HISTOGRAM_MAX_BINS:
            return count >= MIN_CATEGORIES
    step = (high - low) / (HISTOGRAM_MAX_BINS - 1)
    if not isfinite(step) or step <= 0:
        return False
    count = bins(step)
    # Keep the hard cap even at floating-point boundaries in the fallback calculation.
    return count is not None and MIN_CATEGORIES <= count <= HISTOGRAM_MAX_BINS


def _metric_charts(table: MetricTable) -> list[AllowedChart]:
    items = [(row.channel, value) for row in table.rows if (value := _number(row.value)) is not None]
    if not items:
        return []
    label = _LABELS.get(table.metric, table.metric)
    charts = [_option("metric:kpi", "kpi", ("single_value",), label)]
    if len(items) < MIN_CATEGORIES:
        return charts
    if table.group == "channel":
        title = f"{label} theo kênh"
        charts.append(_option(
            f"{table.metric}_by_channel:hbar", "hbar", ("ranking", "comparison", "part_to_whole"), title, len(items),
        ))
        paid = [value for _, value in items if value != 0]
        if table.metric in ADDITIVE_METRICS and MIN_CATEGORIES <= len(paid) <= DONUT_MAX_SLICES and min(paid) > 0:
            charts.append(_option(f"{table.metric}_by_channel:donut", "donut", ("part_to_whole",), title))
        return charts
    charts.append(_option(
        "metric_by_campaign:hbar", "hbar", ("ranking", "comparison"), f"{label} theo campaign", len(items),
    ))
    charts.extend(_channel_charts(items, table.metric))
    if _has_histogram([value for _, value in items]):
        charts.append(_option("metric_distribution:histogram", "histogram", ("distribution",), f"Phân phối {label}"))
    return charts


def _trend_charts(table: TrendTable) -> list[AllowedChart]:
    if not table.rows or not table.periods:
        return []
    drawable_rows = sum(any(_number(value) is not None for value in row.values) for row in table.rows)
    totals = [_number(value) for value in table.totals]
    if not drawable_rows and all(value is None for value in totals):
        return []
    label = _LABELS.get(table.metric, table.metric)
    charts = [_option("trend_latest:kpi", "kpi", ("single_value",), f"{label} kỳ mới nhất")]
    word = "kênh" if table.group == "channel" else "campaign"
    enough_periods = len(table.periods) >= LINE_MIN_POINTS
    has_totals = len(table.rows) >= MIN_CATEGORIES
    known_totals = sum(value is not None for value in totals)
    latest = [(row.channel, value) for row in table.rows if (value := _number(row.values[-1])) is not None]
    if enough_periods and drawable_rows:
        charts.append(_option(
            "trend_by_campaign:line", "line", ("change_over_time",), f"{label} theo {word}",
            drawable_rows, limit=LINE_MAX_SERIES,
        ))
    # Exactly two periods is a comparison: each campaign's old and new value side by side.
    # Two total columns only repeat the headline number, so they are a fallback there.
    pairs = len(table.periods) == 2 and drawable_rows >= MIN_CATEGORIES
    if pairs:
        charts.append(_option(
            "trend_by_campaign:column_grouped", "column_grouped", ("comparison", "change_over_time"),
            f"{label} theo {word} qua hai kỳ", drawable_rows,
        ))
    totals_option = [_option(
        "trend_total:column", "column", () if pairs else ("change_over_time", "comparison"), f"{label} chung mỗi kỳ",
    )] if len(table.periods) >= MIN_CATEGORIES and has_totals and known_totals >= MIN_CATEGORIES else []
    if not pairs:
        charts.extend(totals_option)
    channel = _channel_charts(latest, table.metric)
    by_campaign = [_option(
        "trend_latest_by_campaign:hbar", "hbar", ("ranking", "comparison"), f"{label} kỳ mới nhất", len(latest),
    )] if len(latest) >= MIN_CATEGORIES else []
    # Follow the FE's default charts, then its extra charts, so an unknown intent has the same fallback.
    latest_view = channel[:1] if table.metric in ADDITIVE_METRICS else by_campaign
    if pairs and table.metric not in ADDITIVE_METRICS:
        charts.extend(totals_option + latest_view)  # both extra: the pairs already show these values
    else:
        charts.extend(latest_view + (totals_option if pairs else []))
    if enough_periods and has_totals and known_totals >= LINE_MIN_POINTS:
        charts.append(_option("trend_total:line", "line", ("change_over_time",), f"{label} chung mỗi kỳ"))
    if table.metric in ADDITIVE_METRICS:
        charts.extend(channel[1:])
        charts.extend(by_campaign)
    return charts


def _spend_items(rows: list[EvidenceRow]) -> list[tuple[str | None, float]]:
    return [(row.channel, value) for row in rows if (value := _number(row.ad_spend)) is not None]


def allowed_charts(report: EvidenceBundle | PublishedReport | DraftReport) -> list[AllowedChart]:
    """Return only supported charts, with table last; select one report shape exactly as the FE does."""
    data = report.evidence if isinstance(report, DraftReport) else report
    if data.trend_table is not None:
        charts = _trend_charts(data.trend_table)
    elif data.metric_table is not None:
        charts = _metric_charts(data.metric_table)
    else:
        comparison = data.comparisons[0] if data.comparisons else None
        period = comparison.target_period if comparison else max((row.period for row in data.rows), default=None)
        rows = [row for row in data.rows if row.period == period]
        if comparison:
            all_comparisons = data.comparisons or []
            metric = "reconciled_roas" if any(c.metric == "reconciled_roas" for c in all_comparisons) else comparison.metric
            items = [
                c for c in all_comparisons if c.metric == metric
                and (_number(c.base_value) is not None or _number(c.target_value) is not None)
            ]
            charts = [_option("comparison:kpi", "kpi", ("single_value", "comparison"), "So sánh hai kỳ")] if rows else []
            if items:
                charts.append(_option(
                    "comparison_by_campaign:column_grouped", "column_grouped", ("comparison", "change_over_time"),
                    f"{_LABELS.get(metric, metric)} theo campaign qua hai kỳ", len(items),
                ))
                # A campaign with rows in only one period has no change to draw: missing is not zero.
                known = {(row.period, row.campaign_id) for row in data.rows}
                both = [c for c in items if {(c.base_period, c.campaign_id), (c.target_period, c.campaign_id)} <= known]
                if metric in ROAS_METRICS and len(both) >= MIN_CATEGORIES:
                    charts.append(_option(
                        "comparison_drivers:diverging_bar", "diverging_bar", ("comparison",),
                        f"Vì sao {_LABELS[metric]} đổi: chi phí và doanh thu tăng giảm bao nhiêu", len(both),
                    ))
                diffs = [c for c in items if _number(c.diff) is not None]
                if len(diffs) >= MIN_CATEGORIES:
                    charts.append(_option(
                        "comparison_diff:diverging_bar", "diverging_bar", ("deviation", "ranking"),
                        f"Chênh lệch {_LABELS.get(metric, metric)}", len(diffs),
                    ))
                charts.extend(_channel_charts(_spend_items(rows), "ad_spend"))
        else:
            charts = [_option("roas:kpi", "kpi", ("single_value",), "ROAS kỳ mới nhất")] if rows else []
            if len(rows) >= MIN_CATEGORIES:
                pairs = [r for r in rows if _number(r.reported_roas) is not None or _number(r.reconciled_roas) is not None]
                if len(pairs) >= MIN_CATEGORIES:
                    charts.append(_option(
                        "roas_by_campaign:hbar_grouped", "hbar_grouped", ("deviation", "comparison", "ranking"),
                        "Reported và Reconciled ROAS theo campaign", len(pairs),
                    ))
                charts.append(_option(
                    "spend_revenue_by_campaign:column_grouped", "column_grouped", ("comparison",),
                    "Chi phí và doanh thu đối soát theo campaign", len(rows),
                ))
                channel = _channel_charts(_spend_items(rows), "ad_spend")
                charts.extend(channel[:1])
                roas_values = [value for row in rows if (value := _number(row.reconciled_roas)) is not None]
                if _has_histogram(roas_values):
                    charts.append(_option(
                        "roas_distribution:histogram", "histogram", ("distribution",), "Phân phối Reconciled ROAS",
                    ))
                charts.extend(channel[1:])
    if charts:
        charts.append(_option("detail:table", "table", ("lookup",), "Bảng chi tiết"))
    return charts


def check_choice(chart_id: str, charts: Sequence[AllowedChart]) -> AllowedChart | None:
    """An ID is accepted only from this report's allowlist, never merely from the set of known kinds."""
    return next((chart for chart in charts if chart.id == chart_id), None)


def default_chart(charts: Sequence[AllowedChart], intent: ChartIntent | None = None) -> AllowedChart | None:
    for kind in _PREFERENCES.get(intent, ()):
        match = next((chart for chart in charts if chart.kind == kind and intent in chart.intents), None)
        if match is not None:
            return match
    return next((chart for chart in charts if chart.kind not in ("kpi", "table")), charts[0] if charts else None)
