"""B's standalone writer and grounding policy for proposed metric evidence."""

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from src.agents.capability_registry import MetricScope
from src.agents.query_registry import METRIC_REGISTRY
from src.models.manager_amount import AdjustedTotal
from src.services.report_grounding import GroundingResult

METRIC_LABELS = {
    "ad_spend": "Chi phí quảng cáo",
    "attributed_revenue": "Doanh thu quy gán",
    "reconciled_revenue": "Doanh thu đối soát",
    "reported_roas": "Reported ROAS",
    "reconciled_roas": "Reconciled ROAS",
}
COVERAGE_LABELS = {
    "marketing_campaigns": "tập chiến dịch Marketing theo kế hoạch",
    "sales_attributed_campaigns": "tập chiến dịch được Sales phân bổ doanh thu",
    "marketing_left_join_sales": "tập chiến dịch Marketing đối soát với Sales",
}


def format_value(value: Decimal, unit: str, *, exact: bool = False) -> str:
    """Format one summary number; VND amounts get Vietnamese thousand separators, ratios stay as is.

    Money is written to the đồng, "." groups thousands: an order shared by three campaigns used to read
    "37.703.218,91634585 VND". The table next to the text keeps the full value. Ratios ("lần") keep ``f"{value:f}"``.

    Args:
        value: Number from the evidence (never float).
        unit: Unit label shown after the number, e.g. "VND" or "lần".
        exact: Keep the decimals ("," marks them): for a number the Manager typed, not one the app worked out.

    Returns:
        The number text without the unit, e.g. ``Decimal("400000000.00")`` with "VND"
        → "400.000.000", ``Decimal("1234.50")`` → "1.235" ("1.234,5" when exact), ``Decimal("2.50")`` with "lần" → "2.50".
    """
    if unit != "VND":
        return f"{value:f}"
    if not exact:
        value = value.quantize(Decimal(1), rounding=ROUND_HALF_UP) + 0  # + 0: no "-0"
    text = f"{value.normalize() if value == value.to_integral_value() else value:f}"
    sign, text = ("-", text[1:]) if text.startswith("-") else ("", text)
    whole, _, fraction = text.partition(".")
    fraction = fraction.rstrip("0")
    grouped = f"{int(whole):,}".replace(",", ".")
    return f"{sign}{grouped},{fraction}" if fraction else f"{sign}{grouped}"


def shown_roas(value: float) -> float:
    """Round a stored ROAS for the text, the way every other report rounds it: 38.09378487616059 → 38.09, 5.0 → 5.0.

    The evidence keeps the full value; the seed has round ROAS only, so the long ones showed up with uneven amounts.
    """
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


class ChannelValue(BaseModel):
    """One channel of a per-channel report; ``value`` is None for a ROAS without spend."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str = Field(min_length=1)
    value: Decimal | None = Field(default=None, allow_inf_nan=False)


class LeftOut(BaseModel):
    """Sales revenue a Reconciled ROAS does not count, because its sources ran no ads in the period.

    ``values`` has one amount per period of the report, None where nothing is left out; ``sources`` go from most to least.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)
    values: tuple[Decimal | None, ...] = Field(min_length=1)
    sources: tuple[str, ...] = Field(min_length=1)


LEFT_OUT_REASON = "của nguồn không chạy quảng cáo trong kỳ"
_SOURCES_SHOWN = 3


def left_out_names(left_out: LeftOut) -> str:
    """Name the biggest sources: "Email Organic, SEO, Zalo và 2 nguồn khác"."""
    names, more = ", ".join(left_out.sources[:_SOURCES_SHOWN]), len(left_out.sources) - _SOURCES_SHOWN
    return f"{names} và {more} nguồn khác" if more > 0 else names


def left_out_sentence(left_out: LeftOut) -> str:
    """Say what a one-period ROAS leaves out: "Chưa tính 150.000.000 VND doanh thu của nguồn không chạy quảng cáo trong kỳ: email_organic.\""""
    return f"Chưa tính {format_value(left_out.values[0], 'VND')} VND doanh thu {LEFT_OUT_REASON}: {left_out_names(left_out)}."


class MetricReportInput(BaseModel):
    """Input proposed for C/A. The writer consumes evidence and performs no aggregation."""

    model_config = ConfigDict(extra="forbid", frozen=True)
    metric: str
    # 1 tháng / tuần ("2026-10", "2026-W40") hoặc khoảng cộng dồn ("Q3/2026", "08–09/2026", "11/2026–01/2027", "W36–W38/2026").
    period: str = Field(
        pattern=r"^(?:\d{4}-(?:0[1-9]|1[0-2]|W(?:0[1-9]|[1-4]\d|5[0-3]))"
        r"|W(?:0[1-9]|[1-4]\d|5[0-3])(?:/\d{4})?–W(?:0[1-9]|[1-4]\d|5[0-3])/\d{4}"
        r"|Q[1-4]/\d{4}|(?:0[1-9]|1[0-2])–(?:0[1-9]|1[0-2])/\d{4}|(?:0[1-9]|1[0-2])/\d{4}–(?:0[1-9]|1[0-2])/\d{4})$"
    )
    scope: MetricScope
    coverage: Literal["marketing_campaigns", "sales_attributed_campaigns", "marketing_left_join_sales"]
    campaign_count: int = Field(ge=0)  # số dòng của bảng; scope "channel" thì là số kênh
    by_channel: tuple[ChannelValue, ...] = ()  # chỉ khi scope = "channel", theo thứ tự viết trong lời
    total_value: Decimal | None = Field(default=None, allow_inf_nan=False)
    adjustment: AdjustedTotal | None = None  # số tiền Manager đưa vào + kết quả sau khi cộng / trừ vào total_value
    left_out: LeftOut | None = None  # chỉ ROAS đối soát: doanh thu Sales không nằm trong ROAS
    source_query_ids: tuple[str, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_evidence(self):
        metric = METRIC_REGISTRY.get(self.metric)
        # Khoảng cộng dồn ("Q3/2026") có 1 query / domain / tháng → số query là bội của số domain.
        span = not re.fullmatch(r"\d{4}-(?:\d{2}|W\d{2})", self.period)
        domain_count = len(metric.domains) if metric else 0
        query_count = len(self.source_query_ids)
        if (
            metric is None
            or (query_count != domain_count and not (span and query_count % domain_count == 0))
            or len(set(self.source_query_ids)) != len(self.source_query_ids)
            or any(not query_id.strip() for query_id in self.source_query_ids)
        ):
            raise ValueError("Missing or incompatible metric provenance")
        expected_coverage = (
            "marketing_left_join_sales" if len(metric.domains) > 1
            else "sales_attributed_campaigns" if "sales" in metric.domains
            else "marketing_campaigns"
        )
        if self.coverage != expected_coverage:
            raise ValueError("Incompatible metric coverage")
        if (self.scope == "campaign" or self.campaign_count == 0) and self.total_value is not None:
            raise ValueError("Unexpected total value")
        if len(self.by_channel) != (self.campaign_count if self.scope == "channel" else 0):
            raise ValueError("Channel values do not match the scope")
        if self.scope != "campaign" and self.campaign_count and not metric.inputs and self.total_value is None:
            raise ValueError("Missing total value")
        if self.adjustment is not None and (
            self.total_value is None or metric.inputs or self.adjustment.result != self.adjustment.applied_to(self.total_value)
        ):
            raise ValueError("Adjustment does not match the total value")
        if self.left_out is not None and (self.metric != "reconciled_roas" or len(self.left_out.values) != 1):
            raise ValueError("Unexpected left-out revenue")
        return self


def render_metric_summary(evidence: MetricReportInput) -> str:
    note = f" {left_out_sentence(evidence.left_out)}" if evidence.left_out else ""
    return f"{_answer(evidence)}{note}"


def _answer(evidence: MetricReportInput) -> str:
    prefix = f"{METRIC_LABELS[evidence.metric]} kỳ {evidence.period} trên {COVERAGE_LABELS[evidence.coverage]}."
    if evidence.campaign_count == 0:
        return f"{prefix} Không có dữ liệu."
    if evidence.scope == "campaign":
        return f"{prefix} Bảng kết quả có {evidence.campaign_count} chiến dịch."
    if evidence.scope == "channel":
        return f"{prefix} {_per_channel(evidence)}"
    if evidence.total_value is None:
        return f"{prefix} Không xác định được giá trị tổng hợp."
    unit = "lần" if METRIC_REGISTRY[evidence.metric].inputs else "VND"
    return f"{prefix} Giá trị tổng hợp là {format_value(evidence.total_value, unit)} {unit}.{_adjusted(evidence.adjustment, unit)}"


def _per_channel(evidence: MetricReportInput) -> str:
    """"Từng kênh: Facebook 400.000.000 VND, Email 0 VND. Tổng 880.000.000 VND."; ROAS: "Chung 2.50 lần" (Σ / Σ, không cộng các kênh)."""
    ratio = bool(METRIC_REGISTRY[evidence.metric].inputs)
    unit = "lần" if ratio else "VND"

    def say(value: Decimal | None) -> str:
        return "không chi tiền" if value is None else f"{format_value(value, unit)} {unit}"

    listed = ", ".join(f"{item.name} {say(item.value)}" for item in evidence.by_channel)
    return f"Từng kênh: {listed}. {'Chung' if ratio else 'Tổng'} {say(evidence.total_value)}."


def _adjusted(change: AdjustedTotal | None, unit: str) -> str:
    """" Trừ 20.000.000 VND do Manager đưa vào (ngân sách dự phòng), còn 860.000.000 VND.": nói rõ số nào không từ dữ liệu."""
    if change is None:
        return ""
    verb, becomes = ("Cộng", "thành") if change.op == "add" else ("Trừ", "còn")
    note = f" ({change.note})" if change.note else ""
    amount, result = format_value(change.amount, unit, exact=True), format_value(change.result, unit)
    return f" {verb} {amount} {unit} do Manager đưa vào{note}, {becomes} {result} {unit}."


def validate_metric_summary(summary: str, evidence: MetricReportInput) -> GroundingResult:
    # Without the left-out sentence too: drafts written before 2026-12-27 lack it, and the Analyst may drop it, never change it.
    if summary.strip() in {render_metric_summary(evidence), _answer(evidence)}:
        return GroundingResult(True)
    return GroundingResult(False, "unsupported_claim", "Metric summary does not match its evidence.")
