"""Work out the "where is the money leaking" page of one month from loaded files. $0, no LLM.

The page does no arithmetic of its own on raw rows: it asks the app the same approved questions the chat asks (spend,
platform revenue, real revenue per campaign) and only compares the answers. When the files leave something open, the app
is asked twice, once per version of the orders, and the page shows the two ends.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from functools import cache
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "eval" / "numbers")]

import audit  # noqa: E402  (its DuckDB connector runs the app's Postgres SQL)
from loader import MISSING, Loaded  # noqa: E402

LOSING, EARNING, UNSURE = "đang lỗ", "có lãi", "chưa chắc"


@cache
def _schema() -> tuple[str, ...]:
    """Return the app's CREATE statements for DuckDB; translating them takes longer than running them."""
    statements = []
    for domain in ("marketing", "sales"):
        statements += [f"CREATE SCHEMA {domain}", f"SET schema = '{domain}'"]
        for path in sorted((ROOT / "db" / domain / "init").glob("*schema*.sql")):
            statements += audit.sqlglot.transpile(path.read_text(encoding="utf-8"), read="postgres", write="duckdb")
    return tuple(statements)


def open_db(tables: dict[str, list[tuple]]) -> duckdb.DuckDBPyConnection:
    """Create a new database with the app's schema and put the rows in."""
    con = duckdb.connect(config={"threads": 1})
    for statement in _schema():
        con.execute(statement)
    for table, rows in tables.items():
        for start in range(0, len(rows), 50_000):  # whole columns at a time: one row at a time takes minutes for a real shop
            columns = [list(column) for column in zip(*rows[start : start + 50_000], strict=True)]
            con.execute(f"INSERT INTO {table} SELECT {', '.join('unnest(?)' for _ in columns)}", columns)
    return con


def ask(connector, metric: str, start: date, end: date, scope: str | None = "campaign") -> tuple[dict[str, Decimal], Decimal]:
    """Ask the app one approved question; return one value per row, and the total."""
    asked = {"metric": metric, "grain": "month", "filters": {}, "marks": [start, end], "intent": "query_metric", "scope": scope, "span": (0, 1)}
    built = audit.build_query_plan(audit._analysis(asked, {}), validator=audit.AnyQuery(), max_rows_scanned=10**9)
    builder = audit.ReportBuilderAdapter(audit.ReconciliationEngine().reconcile, fallback=audit.ReconciledReportBuilder())
    table = builder.build(built.plan, audit.execute_plan(built.plan, built.bindings, connector)).evidence.metric_table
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


def open_both(loaded: Loaded) -> tuple[audit.DuckConnector, audit.DuckConnector | None, audit.DuckConnector | None]:
    """Return three databases: the highest revenue the files allow, the lowest one when they leave something open, and the
    ads report by campaign when the orders do not know campaigns."""
    high = audit.DuckConnector(open_db(loaded.tables()), None)
    two = not loaded.open_below and {"refund", "refund_day", "open"} & set(loaded.missing)
    low = audit.DuckConnector(open_db(loaded.tables(lowest=True)), None) if two else None
    return high, low, audit.DuckConnector(open_db(loaded.ads), None) if loaded.level != "campaign" else None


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


def build(loaded: Loaded, databases: tuple, start: date, end: date, margin: Decimal) -> Page:
    """Build the page of ``[start, end)``; ``margin`` is the profit left of 1 đồng of revenue before ads, e.g. 0.3."""
    high_db, low_db, ads_db = databases
    spend, spend_all = ask(high_db, "ad_spend", start, end)
    claimed, claimed_all = ask(high_db, "attributed_revenue", start, end)
    high, high_all = ask(high_db, "reconciled_revenue", start, end)
    if loaded.open_below:
        low, low_all = {}, None
    elif low_db is not None:
        low, low_all = ask(low_db, "reconciled_revenue", start, end)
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
        by_platform = ask(ads_db, "attributed_revenue", start, end)[0]
        claims = [Claim(cid, *told[cid], cost, by_platform.get(cid, Decimal(0)), margin) for cid, cost in ask(ads_db, "ad_spend", start, end)[0].items()]
        claims.sort(key=lambda claim: (margin * claim.claimed - claim.spend, claim.key))
    here = [order for order in loaded.orders if start <= order.day < end]
    left_open = {
        "open": any(order.open for order in here),
        "refund": any(order.refund_unknown for order in here),
        "refund_day": any(day is None for order in here for day, _ in order.refunds),
    }
    missing = [MISSING[code] for code in loaded.missing if left_open.get(code, True)] + _calendar(loaded, start, end)
    return Page(start, loaded.level, spend_all, claimed_all, low_all, high_all, lines, others, missing, loaded.notes, claims)
