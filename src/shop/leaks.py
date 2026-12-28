"""Work out the "where is the money leaking" page of one month from a shop's files. $0, no LLM.

The page does no arithmetic of its own on raw rows: it asks the app the same approved questions the chat asks (spend,
platform revenue, real revenue per campaign) and only compares the answers. When the files leave something open, the app
is asked twice, once per version of the orders, and the page shows the two ends.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from src.agents.plan_builder import build_query_plan
from src.agents.planner_models import AnalysisFilters, PlannerAnalysis, PlannerStatus
from src.agents.query_registry import METRIC_REGISTRY, Domain, PlannerIntent
from src.services.executor import execute_plan
from src.services.reconciled_report_builder import ReconciledReportBuilder
from src.services.reconciliation import ReconciliationEngine
from src.services.report_builder_adapter import ReportBuilderAdapter
from src.shop.database import ShopDatabase
from src.shop.reader import MISSING, Loaded

LOSING, EARNING, UNSURE = "đang lỗ", "có lãi", "chưa chắc"


class ApprovedOnly:
    """The chat's SQL checker needs the app's Postgres. The SQL here is always the approved template itself."""

    def validate_sql(self, domain, sql) -> None:
        return None

    def estimate_rows(self, domain, sql, params) -> int:
        return 1


def ask(shop: ShopDatabase, metric: str, start: date, end: date, as_of: date) -> tuple[dict[str, Decimal], Decimal]:
    """Ask the app one approved question about ``[start, end)``; return one value per campaign, and the total.

    ``as_of`` is the last day the shop's files know about, in place of the one written in the catalog for the sample data.
    """
    needs = METRIC_REGISTRY[metric].domains
    analysis = PlannerAnalysis(
        status=PlannerStatus.READY, intent=PlannerIntent.QUERY_METRIC, metrics=[metric], domains=[domain for domain in Domain if domain in needs],
        filters=AnalysisFilters(grain="month", period_start=start, period_end=end), metric_scope="campaign",
    )
    built = build_query_plan(analysis, validator=ApprovedOnly(), max_rows_scanned=10**9)
    bindings = {query: {name: as_of if name == "as_of_date" else value for name, value in values.items()} for query, values in built.bindings.items()}
    results = execute_plan(built.plan, bindings, shop)
    if failed := [result.query_id for result in results if result.status != "ok"]:
        raise RuntimeError(f"the shop database could not answer {metric}: {failed}")  # never show a page with a hole in it
    table = ReportBuilderAdapter(ReconciliationEngine().reconcile, fallback=ReconciledReportBuilder()).build(built.plan, results).evidence.metric_table
    rows = {row.campaign_id: Decimal(str(row.value)) for row in table.rows if row.value is not None} if table else {}
    return rows, sum(rows.values(), Decimal(0))


@dataclass
class Line:
    """One campaign, one channel, or the whole shop."""

    key: str
    name: str
    channel: str
    spend: Decimal
    claimed: Decimal
    low: Decimal | None  # None: the files give no lower end
    high: Decimal
    margin: Decimal

    @property
    def loss(self) -> tuple[Decimal, Decimal | None]:
        """Return the money lost: at least, at most (None: no upper end)."""
        least = max(Decimal(0), self.spend - self.margin * self.high)
        return least, None if self.low is None else max(Decimal(0), self.spend - self.margin * self.low)

    @property
    def verdict(self) -> str:
        if self.margin * self.high < self.spend:
            return LOSING
        return EARNING if self.low is not None and self.margin * self.low >= self.spend else UNSURE


@dataclass
class Claim:
    """One campaign by the platform's own words, for files whose orders do not say which campaign they came from."""

    key: str
    name: str
    channel: str
    spend: Decimal
    claimed: Decimal
    margin: Decimal

    @property
    def losing(self) -> bool:
        """Whether it loses money even if every đồng the platform claims is real. The other way round proves nothing."""
        return self.margin * self.claimed < self.spend


@dataclass
class Page:
    month: date
    level: str
    spend: Decimal
    claimed: Decimal
    low: Decimal | None  # real revenue of every completed order, ads or not
    high: Decimal
    lines: list[Line]
    without_ads: dict[str, tuple[Decimal | None, Decimal]]
    missing: list[str]
    notes: list[str] = field(default_factory=list)
    claims: list[Claim] = field(default_factory=list)

    @property
    def claimed_too_much(self) -> Decimal:
        """Return what the platforms claimed beyond everything the shop sold: certain, whatever campaign each order belongs to."""
        return max(Decimal(0), self.claimed - self.high)


def open_both(loaded: Loaded, folder: Path | None = None) -> tuple[ShopDatabase, ShopDatabase | None, ShopDatabase | None]:
    """Return three databases: the highest revenue the files allow, the lowest one when they leave something open, and the
    ads report by campaign when the orders do not know campaigns. ``folder`` keeps them as files, else they are in memory."""
    def new(name: str, tables: dict[str, list[tuple]]) -> ShopDatabase:
        return ShopDatabase.create(tables, folder / f"{name}.duckdb" if folder else None)

    high = new("high", loaded.tables())
    two = not loaded.open_below and {"refund", "refund_day", "open"} & set(loaded.missing)
    low = new("low", loaded.tables(lowest=True)) if two else None
    return high, low, new("ads", loaded.ads) if loaded.level != "campaign" else None


def _calendar(loaded: Loaded, start: date, end: date) -> list[str]:
    """Return what the files leave out of this month: days before the first line, after the last one, and holes in the ads."""
    said, last_day = [], end - timedelta(days=1)
    for what, seen in (("Báo cáo quảng cáo", loaded.ads_days), ("File đơn", {order.day for order in loaded.orders})):
        inside = sorted(day for day in seen if start <= day < end)
        if not inside:
            said.append(f"{what} không có dòng nào trong tháng này.")
        elif min(seen) > start or max(seen) < last_day:
            said.append(f"{what} chỉ có từ {max(start, min(seen)):%d/%m} đến {min(last_day, max(seen)):%d/%m}.")
    whole = (max(loaded.ads_days) - min(loaded.ads_days)).days + 1
    if len(loaded.ads_days) >= 0.9 * whole:  # a report that skips many days is a shop that does not advertise daily
        holes = [day for number in range(whole) if start <= (day := min(loaded.ads_days) + timedelta(days=number)) < end and day not in loaded.ads_days]
        if holes:
            said.append(f"Báo cáo quảng cáo trống ngày {', '.join(f'{day:%d/%m}' for day in holes)}: nếu hôm đó có chạy thì tiền chi thật cao hơn.")
    return said


def build(loaded: Loaded, databases: tuple, start: date, end: date, margin: Decimal, as_of: date | None = None) -> Page:
    """Build the page of ``[start, end)``; ``margin`` is the profit left of 1 đồng of revenue before ads, e.g. 0.3."""
    as_of = as_of or loaded.last_day
    high_db, low_db, ads_db = databases
    spend, spend_all = ask(high_db, "ad_spend", start, end, as_of)
    claimed, claimed_all = ask(high_db, "attributed_revenue", start, end, as_of)
    high, high_all = ask(high_db, "reconciled_revenue", start, end, as_of)
    if loaded.open_below:
        low, low_all = {}, None
    elif low_db is not None:
        low, low_all = ask(low_db, "reconciled_revenue", start, end, as_of)
    else:
        low, low_all = high, high_all
    names = {cid: (name, channel) for cid, name, channel in loaded.campaigns}

    def lowest(cid: str) -> Decimal | None:
        return None if low_all is None else low.get(cid, Decimal(0))

    # For the whole shop, "real" holds the orders that came without ads too: it can prove a loss, never a profit.
    lines = [Line(cid, *names[cid], cost, claimed.get(cid, Decimal(0)), None if loaded.level == "total" else lowest(cid), high.get(cid, Decimal(0)), margin) for cid, cost in spend.items()]
    lines.sort(key=lambda line: (-line.loss[0], -line.spend, line.key))
    others = {cid: (lowest(cid), value) for cid, value in high.items() if cid not in spend}
    claims = []
    if ads_db is not None:
        told = {cid: (name, channel) for cid, name, channel in loaded.ads["marketing.campaigns"]}
        by_platform = ask(ads_db, "attributed_revenue", start, end, as_of)[0]
        claims = [Claim(cid, *told[cid], cost, by_platform.get(cid, Decimal(0)), margin) for cid, cost in ask(ads_db, "ad_spend", start, end, as_of)[0].items()]
        claims.sort(key=lambda claim: (margin * claim.claimed - claim.spend, claim.key))
    here = [order for order in loaded.orders if start <= order.day < end]
    left_open = {
        "open": any(order.open for order in here),
        "refund": any(order.refund_unknown for order in here),
        "refund_day": any(day is None for order in here for day, _ in order.refunds),
    }
    missing = [MISSING[code] for code in loaded.missing if left_open.get(code, True)] + _calendar(loaded, start, end)
    return Page(start, loaded.level, spend_all, claimed_all, low_all, high_all, lines, others, missing, loaded.notes, claims)


def facts(page: Page) -> dict:
    """Return the page as plain numbers. The gross margin is not in it: the reader moves it on the screen."""
    def number(value: Decimal | None) -> float | None:
        return None if value is None else float(value)

    return {
        "level": page.level, "spend": number(page.spend), "claimed": number(page.claimed), "low": number(page.low), "high": number(page.high), "missing": page.missing,
        "lines": [{"name": line.name, "channel": line.channel, "spend": number(line.spend), "claimed": number(line.claimed), "low": number(line.low), "high": number(line.high)} for line in page.lines],
        "others": [{"name": cid, "high": number(high)} for cid, (_, high) in page.without_ads.items() if high],
        "claims": [{"name": claim.name, "channel": claim.channel, "spend": number(claim.spend), "claimed": number(claim.claimed)} for claim in page.claims],
    }
