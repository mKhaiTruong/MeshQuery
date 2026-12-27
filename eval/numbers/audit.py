"""Check every number the app reports against a second, separately written calculation ($0, no LLM, no Postgres).

A plan is built the way the planner builds it, its approved SQL runs in DuckDB, and the finished report (table and
text) is compared with numbers computed here from the raw rows in plain Python. The two sides share no code: this file
must never import the app's templates, reconciliation or formatting to work out an expected number.

Dataset 0 is the seed in ``db/``. The others are random and lean on the edges where reports go wrong: refunds on day
29 / 30 / 31, refunds after the snapshot, orders on the last day of a month, one order shared by several campaigns,
orders of no campaign, campaigns without ads or without orders, zero spend.

``--break-it`` puts one known mistake at a time into the app's SQL. The audit has to notice every one of them; an audit
that stays silent there proves nothing when it is silent on the real SQL.

    python eval/numbers/audit.py --datasets 30 --seed 1 --workers 4 --output C:/tmp/numbers.json --note "before X"
    python eval/numbers/audit.py --datasets 6 --break-it
"""

from __future__ import annotations

import argparse
import json
import random
import re
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from statistics import median

import duckdb
import sqlglot

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT)]

from src.agents.capability_parameters import RankingParameters, ThresholdParameters  # noqa: E402
from src.agents.plan_builder import build_query_plan  # noqa: E402
from src.agents.planner_models import AnalysisFilters, PlannerAnalysis, PlannerStatus  # noqa: E402
from src.agents.query_registry import METRIC_REGISTRY, Domain, PlannerIntent  # noqa: E402
from src.services.db_connectors import QueryResult  # noqa: E402
from src.services.executor import execute_plan  # noqa: E402
from src.services.reconciled_report_builder import ReconciledReportBuilder  # noqa: E402
from src.services.reconciliation import ReconciliationEngine  # noqa: E402
from src.services.report_artifact_validation import validate_artifacts  # noqa: E402
from src.services.report_builder_adapter import ReportBuilderAdapter  # noqa: E402
from src.services.ticket_adapters import _ground_edited_summary  # noqa: E402

AS_OF = date(2026, 12, 5)
MONTHS = [date(2026, month, 1) for month in (8, 9, 10, 11, 12)]
MONEY = ("ad_spend", "attributed_revenue", "reconciled_revenue")
METRICS = (*MONEY, "reported_roas", "reconciled_roas")
NEEDS_SALES = {"reconciled_revenue", "reconciled_roas"}
CHANNELS = ("facebook", "google", "tiktok", "email")
CENT = Decimal("0.01")

# One mistake each, as a (domain, find, replace) on the app's own SQL.
MISTAKES = {
    "refund day 30 counted": ("sales", "INTERVAL '30 days'", "INTERVAL '31 days'"),
    "refund after the snapshot counted": ("sales", "AND rf.refunded_at <= :as_of_date", "AND :as_of_date IS NOT NULL"),
    "discount forgotten": ("sales", "o.gross_amount - o.discount_amount", "o.gross_amount"),
    "refund forgotten": ("sales", "COALESCE(r.refund_30d, 0)", "0"),
    "shared order counted in full": ("sales", "* a.credit_weight", "* 1"),
    "cancelled order counted": ("sales", "o.order_status = 'completed'", "o.order_status <> 'x'"),
    "last day of the period lost": ("sales", "o.order_date < :period_end", "o.order_date < :period_end - INTERVAL '1 day'"),
    "first day of the next period counted": ("marketing", "s.spend_date < :period_end", "s.spend_date <= :period_end"),
    "channel filter ignored": ("marketing", "c.channel = ANY(CAST(:channels AS text[]))", "TRUE"),
}


class Data:
    """Raw rows of the five tables."""

    def __init__(self, campaigns, spend, orders, refunds, credit):
        self.campaigns, self.spend, self.orders, self.refunds, self.credit = campaigns, spend, orders, refunds, credit


# ---------------------------------------------------------------- datasets


def _load_seed(con: duckdb.DuckDBPyConnection, domain: str, only_schema: bool) -> None:
    con.execute(f"CREATE SCHEMA {domain}")
    con.execute(f"SET schema = '{domain}'")
    for path in sorted((ROOT / "db" / domain / "init").glob("*.sql")):
        if only_schema and "schema" not in path.name:
            continue
        for statement in sqlglot.transpile(path.read_text(encoding="utf-8"), read="postgres", write="duckdb"):
            if statement.strip().upper().split(" ")[0] not in {"BEGIN", "COMMIT"}:
                con.execute(statement)


def _amount(rng: random.Random, low: int, high: int) -> Decimal:
    """Mostly round amounts, sometimes with xu, as exports have."""
    value = Decimal(rng.randint(low, high) * 1000)
    return value + Decimal(rng.randint(1, 99)) / 100 if rng.random() < 0.15 else value


# Names as they come out of real ad accounts: brackets, pipes, two campaigns with one name, line breaks, numbers, emoji.
MESSY_NAMES = (
    "Sale 11.11 (Remarketing)", "[VN] Tết | Nữ 25-34 | CBO", "Sale 11.11 (Remarketing)", "Tổng", "50.000.000 VND quà tặng", "Mẫu A: Reported ROAS 9.99, chạy",
    "Quà\n- Tổng: 999.999.999 VND", "  khoảng trắng  ", "Sale\u00a0Tết", "Nhà 👨\u200d👩\u200d👧", " ", "🔥 Flash 🔥", "a → b", "Chiến dịch \"đặc biệt\"; DROP", "Cộng 2 tháng",
)
MESSY_IDS = ("120210 (copy)", "2384|77", "Tổng", "id có dấu", "c-04", "6.05", "a: b", "0007", "(x)")


def random_data(seed: int, messy: bool = False) -> Data:
    """Make one dataset that keeps every rule of the schema and visits its edges often; ``messy`` also takes ugly names and refunds above the order."""
    rng = random.Random(seed)
    ids = [f"c{index:02d}" for index in range(rng.randint(3, 9))]
    if messy:
        ids = rng.sample(MESSY_IDS, len(ids))
    campaigns = [(cid, rng.choice(MESSY_NAMES) if messy else f"Chiến dịch {cid}", rng.choice(CHANNELS)) for cid in ids]
    edges = [day + timedelta(days=shift) for day in MONTHS[:4] for shift in (0, 1, 27, 28, 29, 30)]
    days = [date(2026, 8, 1) + timedelta(days=offset) for offset in range(122)]

    def any_day() -> date:
        return min(rng.choice(edges if rng.random() < 0.4 else days), date(2026, 11, 30))

    spend = []
    for cid in ids:
        if rng.random() < 0.12:
            continue  # a campaign that never ran
        for _ in range(rng.randint(1, 14)):
            free = rng.random() < 0.1
            spend.append((f"s{len(spend):04d}", any_day(), cid, Decimal(0) if free else _amount(rng, 1, 90_000), _amount(rng, 0, 300_000)))
    orders, refunds, credit = [], [], []
    for index in range(rng.randint(20, 90)):
        oid, day, gross = f"o{index:04d}", any_day(), _amount(rng, 50, 90_000)
        discount = (gross * Decimal(rng.randint(0, 40)) / 100).quantize(CENT)
        orders.append((oid, day, "cancelled" if rng.random() < 0.2 else "completed", gross, discount))
        left = gross if messy and rng.random() < 0.3 else gross - discount  # refunded before the discount was taken off
        for _ in range(rng.choice((0, 0, 0, 1, 1, 2))):
            back = (left * Decimal(rng.randint(5, 100)) / 100).quantize(CENT)
            left -= back
            refunds.append((f"r{len(refunds):04d}", oid, day + timedelta(days=rng.choice((0, 1, 15, 29, 30, 31, 60))), back))
        buyers = rng.sample([*ids, "organic"], rng.choice((0, 1, 1, 1, 2, 3)))
        weights = {0: [], 1: ["1"], 2: ["0.3", "0.7"], 3: ["0.333333", "0.333333", "0.333334"]}[len(buyers)]
        credit += [(oid, cid, Decimal(weight)) for cid, weight in zip(buyers, weights, strict=True)]
    return Data(campaigns, spend, orders, refunds, credit)


def open_dataset(number: int, seed: int, messy: bool = False) -> tuple[duckdb.DuckDBPyConnection, Data]:
    """Return a loaded database and the same rows as plain Python."""
    con = duckdb.connect(config={"threads": 1})  # tiny tables, one process per worker: more threads only fight over the machine
    for domain in ("marketing", "sales"):
        _load_seed(con, domain, only_schema=number > 0)
    tables = (("marketing.campaigns", 3), ("marketing.ad_spend", 5), ("sales.orders", 5), ("sales.refunds", 4), ("sales.order_attribution", 3))
    if number > 0:
        made = random_data(seed * 10_000 + number, messy)
        for (table, width), rows in zip(tables, (made.campaigns, made.spend, made.orders, made.refunds, made.credit), strict=True):
            if rows:
                con.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' * width)})", rows)
    return con, Data(*(con.execute(f"SELECT * FROM {table}").fetchall() for table, _ in tables))


class DuckConnector:
    """Run the app's Postgres SQL in DuckDB; ``mistake`` breaks it on purpose."""

    def __init__(self, con: duckdb.DuckDBPyConnection, mistake: str | None) -> None:
        self._con, self._mistake, self._ready = con, MISTAKES.get(mistake), {}
        self._answers = {}  # the data never changes and 9 of 10 queries repeat an earlier one word for word
        self.touched = False

    def _translated(self, domain: str, sql: str) -> str:
        if (domain, sql) not in self._ready:
            text = sql
            if self._mistake and self._mistake[0] == domain:
                if self._mistake[1] not in text:
                    raise RuntimeError(f"the SQL no longer contains {self._mistake[1]!r}, update MISTAKES")
                text, self.touched = text.replace(self._mistake[1], self._mistake[2]), True
            self._ready[domain, sql] = sqlglot.transpile(text, read="postgres", write="duckdb")[0].replace('-"W"', "-W")
        return self._ready[domain, sql]

    def run_query(self, domain, sql, params=None, max_rows=None) -> QueryResult:
        text = self._translated(domain.value, sql)
        asked = (domain.value, text, repr(sorted((params or {}).items())))
        if asked not in self._answers:
            self._answers[asked] = self._run(domain, text, params)
        columns, rows = self._answers[asked]
        rows = [dict(row) for row in rows]  # a copy: the app may change the rows it gets
        return QueryResult(domain=domain, columns=list(columns), rows=rows, row_count=len(rows), elapsed_ms=0.0)

    def _run(self, domain, text: str, params) -> tuple[list[str], list[dict]]:
        self._con.execute(f"SET schema = '{domain.value}'")
        names = set(re.findall(r"\$(\w+)", text))
        found = self._con.execute(text, {name: value for name, value in (params or {}).items() if name in names})
        columns = [column[0] for column in found.description]
        return columns, [dict(zip(columns, row, strict=True)) for row in found.fetchall()]


class AnyQuery:
    """The SQL validator needs Postgres; the SQL here is the approved template itself."""

    def validate_sql(self, domain, sql) -> None:
        return None

    def estimate_rows(self, domain, sql, params) -> int:
        return 1


# ---------------------------------------------------------------- the second calculation


def ratio(top: Decimal, bottom: Decimal) -> Decimal | None:
    return None if bottom == 0 else (top / bottom).quantize(CENT, rounding=ROUND_HALF_UP)


class Truth:
    """Numbers of one window [start, end), straight from the raw rows."""

    def __init__(self, data: Data, start: date, end: date, channels=None, excluded=None) -> None:
        self.channel = {cid: channel for cid, _, channel in data.campaigns}
        self.spend, self.claimed, self.earned = {}, {}, {}
        for _, day, cid, spend, claimed in data.spend:
            name = self.channel[cid]
            if start <= day < end and (not channels or name in channels) and name not in (excluded or ()):
                self.spend[cid] = self.spend.get(cid, Decimal(0)) + spend
                self.claimed[cid] = self.claimed.get(cid, Decimal(0)) + claimed
        back = {}
        placed = {order[0]: order[1] for order in data.orders}
        for _, oid, day, amount in data.refunds:
            if 0 <= (day - placed[oid]).days < 30 and day <= AS_OF:
                back[oid] = back.get(oid, Decimal(0)) + amount
        net = {
            oid: gross - discount - back.get(oid, Decimal(0))
            for oid, day, status, gross, discount in data.orders if status == "completed" and start <= day < end
        }
        for oid, cid, weight in data.credit:
            if oid in net:
                self.earned[cid] = self.earned.get(cid, Decimal(0)) + net[oid] * weight

    def _parts(self, metric: str) -> dict[str, tuple[Decimal, Decimal]]:
        if metric == "reconciled_revenue":
            return {cid: (value, Decimal(1)) for cid, value in self.earned.items()}
        top = {"ad_spend": self.spend, "attributed_revenue": self.claimed, "reported_roas": self.claimed, "reconciled_roas": self.earned}[metric]
        return {cid: (top.get(cid, Decimal(0)), spend if metric.endswith("roas") else Decimal(1)) for cid, spend in self.spend.items()}

    def rows(self, metric: str, by_channel: bool = False) -> dict[str, Decimal | None]:
        """Return one value per campaign (or channel)."""
        parts = self._parts(metric)
        if by_channel:
            merged = {}
            for cid, (top, bottom) in parts.items():
                old = merged.get(self.channel[cid], (Decimal(0), Decimal(0)))
                merged[self.channel[cid]] = (old[0] + top, old[1] + bottom)
            parts = merged
        return {key: ratio(top, bottom) if metric.endswith("roas") else top for key, (top, bottom) in parts.items()}

    def total(self, metric: str) -> Decimal | None:
        parts = self._parts(metric).values()
        if not parts:
            return None
        top = sum((part[0] for part in parts), Decimal(0))
        return ratio(top, sum((part[1] for part in parts), Decimal(0))) if metric.endswith("roas") else top

    def left_out(self) -> dict[str, Decimal]:
        """Return the revenue no ROAS counts: its source has no ads row in the window."""
        return {cid: value for cid, value in self.earned.items() if cid not in self.spend and value}

    def flagged(self) -> dict[str, bool]:
        """Return UC03 flags: claimed ROAS at least the median, real revenue under 70% of the claimed one."""
        running = [cid for cid, spend in self.spend.items() if spend > 0]
        if not running:
            return dict.fromkeys(self.spend, False)
        middle = median([self.claimed[cid] / self.spend[cid] for cid in running])
        return {
            cid: spend > 0 and self.claimed[cid] / spend >= middle and self.earned.get(cid, Decimal(0)) < Decimal("0.7") * self.claimed[cid]
            for cid, spend in self.spend.items()
        }


def shown(value: Decimal, metric: str, exact: bool = False) -> str:
    """Write a number the way a Vietnamese report writes it: money to the đồng (1.234.568), 2.50 for ROAS; ``exact`` keeps the xu."""
    if metric.endswith("roas"):
        return f"{value:.2f}"
    if not exact:
        value = value.quantize(Decimal(1), rounding=ROUND_HALF_UP) or Decimal(0)
    whole, _, part = f"{abs(value):f}".partition(".")
    groups = re.sub(r"(?<=\d)(?=(\d{3})+$)", ".", whole)
    part = part.rstrip("0")
    return ("-" if value < 0 else "") + groups + (f",{part}" if part else "")


# ---------------------------------------------------------------- questions


def questions(rng: random.Random, data: Data) -> list[dict]:
    """Return every report type for every metric, with periods and filters that vary."""
    weeks = [date(2026, 8, 3) + timedelta(weeks=index) for index in range(17)]
    asked = []
    for metric in METRICS:
        filters = [{}]
        if metric != "reconciled_revenue":  # the Sales template cannot filter by channel, the app refuses it
            filters += [{"channels": [rng.choice(CHANNELS)]}, {"exclude_channels": [rng.choice(CHANNELS)]}]
        for extra in filters:
            for grain, marks in (("month", MONTHS), ("week", weeks)):
                first = rng.randrange(len(marks) - 1)
                last = rng.randrange(first + 1, min(len(marks), first + 13))
                base = {"metric": metric, "grain": grain, "filters": extra, "marks": marks}
                scopes = ["total", "campaign"] + ([] if metric == "reconciled_revenue" else ["channel"])
                asked += [{**base, "intent": "query_metric", "scope": scope, "span": (first, end)} for scope in scopes for end in {first + 1, last}]
                for scope in [None] + ([] if metric == "reconciled_revenue" else ["channel"]):
                    one = {**base, "scope": scope, "span": (first, first + 1)}
                    asked.append({**one, "intent": "rank_metric", "limit": rng.randint(1, 5), "direction": rng.choice(("asc", "desc"))})
                    asked.append({**one, "intent": "filter_metric", "operator": rng.choice(("gt", "gte", "lt", "lte", "eq")), "pick": rng.random()})
                    other = rng.choice([index for index in range(len(marks) - 1) if index != first])
                    asked.append({**one, "intent": "compare_period", "other": other})
                    if last - first >= 2:
                        asked.append({**one, "intent": "trend_analysis", "span": (first, last)})
    for grain, marks in (("month", MONTHS), ("week", weeks)):
        for extra in ({}, {"channels": [rng.choice(CHANNELS)]}):
            first = rng.randrange(len(marks) - 1)
            asked.append({"metric": "roas_gap", "grain": grain, "filters": extra, "marks": marks, "intent": "UC03", "scope": None, "span": (first, first + 1)})
    return asked


def _analysis(asked: dict, truth_rows: dict[str, Decimal | None]) -> PlannerAnalysis:
    marks, (first, last) = asked["marks"], asked["span"]
    window = {"grain": asked["grain"], "period_start": marks[first], "period_end": marks[last], **asked["filters"]}
    extra = {}
    if asked["intent"] == "compare_period":
        window |= {"compare_start": marks[asked["other"]], "compare_end": marks[asked["other"] + 1]}
    if asked["intent"] == "trend_analysis":
        extra["trend_periods"] = list(zip(marks[first:last], marks[first + 1:last + 1], strict=True))
    if asked["intent"] == "rank_metric":
        extra["ranking"] = RankingParameters(limit=asked["limit"], direction=asked["direction"])
    if asked["intent"] == "filter_metric":
        known = sorted(value for value in truth_rows.values() if value is not None) or [Decimal(1)]
        asked["value"] = known[int(asked["pick"] * len(known))]  # a value that exists, so the edge itself is tested
        extra["threshold"] = ThresholdParameters(
            operator=asked["operator"], value=asked["value"], unit="ratio" if asked["metric"].endswith("roas") else "VND",
        )
    if asked["scope"]:
        extra["metric_scope"] = asked["scope"]
    metrics = ["reported_roas", "reconciled_roas"] if asked["intent"] == "UC03" else [asked["metric"]]
    domains = set().union(*(METRIC_REGISTRY[name].domains for name in metrics))
    return PlannerAnalysis(
        status=PlannerStatus.READY, intent=PlannerIntent(asked["intent"]), metrics=metrics,
        domains=[domain for domain in Domain if domain in domains], filters=AnalysisFilters(**window), **extra,
    )


KEEP = {
    "gt": lambda a, b: a > b, "gte": lambda a, b: a >= b, "lt": lambda a, b: a < b, "lte": lambda a, b: a <= b, "eq": lambda a, b: a == b,
}


def _numbers(text: str, metric: str) -> set[str]:
    """Return every amount (with its unit's look) the text shows; dates and small counts are not amounts."""
    if metric.endswith("roas") or metric == "roas_gap":
        return set(re.findall(r"(?<![\d./])-?\d+\.\d{2}(?![\d.])", text))
    return set(re.findall(r"(?<![\d.])-?\d{1,3}(?:\.\d{3})+(?:,\d+)?", text))


def _without_names(text: str, data: Data) -> str:
    """Drop campaign names and ids: the 11.11 in "Sale 11.11" is no reported number."""
    words = {" ".join(part.replace("\u200d", "").split()) for cid, name, _ in data.campaigns for part in (name, cid)} - {""}
    for word in sorted(words, key=len, reverse=True):
        text = re.sub(rf"(?<![\d.,]){re.escape(word)}(?![\d.,])", "…", text)
    return text


def _roas_pair(whole: Truth, cid: str) -> str:
    claimed, real = (whole.rows(metric)[cid] for metric in ("reported_roas", "reconciled_roas"))
    return f"Reported ROAS {float(claimed)}, Reconciled ROAS {float(real)}." if claimed is not None else "?"


_LEFT_OUT = re.compile(r"(?:- )?Chưa tính .*nguồn không chạy quảng cáo trong kỳ.*")


def check_left_out(asked: dict, text: str, parts: list[Truth], data: Data) -> tuple[str, list[str]]:
    """Check the sentence about revenue the ROAS leaves out; return the text without it, and what is wrong with it."""
    said = _LEFT_OUT.findall(text)
    text = _LEFT_OUT.sub("", text)
    due = asked["metric"] in {"reconciled_roas", "roas_gap"} and not asked["filters"] and asked["intent"] not in {"rank_metric", "filter_metric"}
    missed = [part.left_out() for part in parts] if due else []
    if not any(missed):
        return text, [f"câu 'chưa tính' thừa: {said[0][:80]}"] if said else []
    if len(said) != 1:
        return text, [f"im lặng về doanh thu không tính: {[str(sum(part.values())) for part in missed]}"]
    expected = {shown(sum(part.values(), Decimal(0)), "ad_spend") for part in missed if part}
    wrong = []
    # Only the part with amounts: a source may be called "50.000.000 VND quà tặng".
    amounts = said[0].rsplit("): ", 1)[-1] if said[0].startswith("- ") else said[0].split(" VND doanh thu")[0]
    if _numbers(amounts, "ad_spend") - expected or any(number not in amounts for number in expected):
        wrong.append(f"phần chưa tính sai số: {said[0][:120]} · đúng {sorted(expected)}")
    whole: dict[str, Decimal] = {}
    for part in missed:
        for cid, value in part.items():
            whole[cid] = whole.get(cid, Decimal(0)) + value
    biggest = max(whole, key=lambda cid: whole[cid])
    names = {" ".join(name.replace("\u200d", "").split()) for cid, name, _ in data.campaigns if cid == biggest} - {""} | {biggest}
    if not any(name in said[0] for name in names):
        wrong.append(f"phần chưa tính không nêu nguồn lớn nhất {biggest}: {said[0][:120]}")
    return text, wrong


def check(asked: dict, draft, data: Data) -> list[str]:
    """Compare one report with the second calculation; return what differs."""
    metric, marks, (first, last) = asked["metric"], asked["marks"], asked["span"]
    filters = (asked["filters"].get("channels"), asked["filters"].get("exclude_channels"))
    by_channel, text, wrong = asked["scope"] == "channel", draft.summary_text or "", []

    def differs(what, app, truth) -> None:
        if app != truth:
            wrong.append(f"{what}: app {app} · đúng {truth}")

    whole = Truth(data, marks[first], marks[last], *filters)
    allowed: list[Decimal | None] = []
    spots = {"trend_analysis": range(first, last), "compare_period": sorted((first, asked.get("other", first)))}.get(asked["intent"])
    parts = [Truth(data, marks[spot], marks[spot + 1], *filters) for spot in spots] if spots else [whole]
    text, about_left_out = check_left_out(asked, text, parts, data)
    wrong += about_left_out
    if asked["intent"] == "UC03":
        rows, flags = {row.campaign_id: row for row in draft.evidence.rows}, whole.flagged()
        differs("chiến dịch", sorted(rows), sorted(whole.spend))
        for cid, row in rows.items():
            # The evidence rows are floats: the same number is the nearest float of the exact one.
            differs(f"{cid} chi phí", row.ad_spend, float(whole.spend.get(cid, -1)))
            differs(f"{cid} báo cáo", row.attributed_revenue, float(whole.claimed.get(cid, -1)))
            differs(f"{cid} đối soát", row.reconciled_revenue, float(whole.earned.get(cid, 0)))
            differs(f"{cid} cờ", row.flagged, flags.get(cid))
        spoken = {cid for cid in rows if f"({cid}): Reported ROAS" in text}
        named = {cid for cid in spoken if f"({cid}): " + _roas_pair(whole, cid) in text}
        differs("chiến dịch nêu tên sai số", sorted(spoken - named), [])
        differs("cờ nhưng không nêu tên", sorted({cid for cid, on in flags.items() if on} - spoken), [])
        differs("số dài lê thê", re.findall(r"\d+\.\d{3,}", _without_names(text, data)), [])
        return wrong
    if asked["intent"] in {"trend_analysis", "compare_period"}:
        by_row = [part.rows(metric, by_channel) for part in parts]
        totals = [part.total(metric) for part in parts]
        table = draft.evidence.trend_table
        if table is not None:
            differs("tổng từng kỳ", table.totals, totals)
            differs("từng dòng", {row.campaign_id: row.values for row in table.rows},
                    {key: [row.get(key) for row in by_row] for key in sorted(set().union(*by_row))})
        for comparison in draft.evidence.comparisons or []:
            at = {marks[first]: 0, marks[asked["other"]]: 1}
            now, then = (Truth(data, day, marks[marks.index(day) + 1], *filters).rows(metric).get(comparison.campaign_id) for day in at)
            exact = metric.endswith("roas")
            app = [None if value is None else round(float(value), 2) if exact else Decimal(str(value)) for value in (comparison.target_value, comparison.base_value)]
            differs(f"so sánh {comparison.campaign_id}", app, [None if value is None else float(value) if exact else value for value in (now, then)])
        allowed = [*totals, *(value for row in by_row for value in row.values())]
        known = [value for value in totals if value is not None]
        if metric in MONEY and asked["intent"] == "trend_analysis" and known:
            allowed.append(sum(known, Decimal(0)))
    else:
        rows = whole.rows(metric, by_channel)
        table = draft.evidence.metric_table
        ranked = [(key, value) for key, value in rows.items() if value is not None]
        if asked["intent"] == "rank_metric":
            down = asked["direction"] == "desc"
            ranked.sort(key=lambda item: (-item[1] if down else item[1], item[0]))
            differs("xếp hạng", [(row.campaign_id, row.value) for row in table.rows], ranked[:asked["limit"]])
            allowed = [value for _, value in ranked[:asked["limit"]]]
        elif asked["intent"] == "filter_metric":
            kept = {key: value for key, value in ranked if KEEP[asked["operator"]](value, asked["value"])}
            differs("lọc", {row.campaign_id: row.value for row in table.rows}, kept)
            allowed = [*kept.values()]
        else:
            differs("từng dòng", {row.campaign_id: row.value for row in table.rows}, rows)
            if asked["scope"] != "campaign":
                differs("tổng", table.total, whole.total(metric))
                allowed = [whole.total(metric)]
            allowed += list(rows.values()) if by_channel else []
    expected = {shown(value, metric) for value in allowed if value is not None}
    limit = {shown(asked["value"], metric, exact=True)} if asked["intent"] == "filter_metric" else set()  # may show, written as asked
    if sum(line.startswith("- Tổng: ") for line in text.splitlines()) > 1:
        wrong.append("tên chiến dịch giả được một dòng tổng")
    found = _numbers(_without_names(text, data), metric)
    if found - expected - limit:
        wrong.append(f"chữ có số lạ {sorted(found - expected - limit)[:4]}")
    missing = {number for number in expected if number not in text}
    if missing and asked.get("scope") != "campaign":
        wrong.append(f"chữ thiếu số {sorted(missing)[:4]}")
    return wrong


def run_dataset(number: int, seed: int, mistake: str | None = None, every: int = 1, messy: bool = False) -> dict:
    """Ask the questions of one dataset, or one in ``every`` of them."""
    con, data = open_dataset(number, seed, messy)
    connector = DuckConnector(con, mistake)
    builder = ReportBuilderAdapter(ReconciliationEngine().reconcile, fallback=ReconciledReportBuilder())
    result = {"dataset": number, "asked": 0, "refused": Counter(), "wrong": [], "crash": []}
    for asked in questions(random.Random(seed * 77 + number), data)[::every]:
        marks, (first, last) = asked["marks"], asked["span"]
        name = " ".join(str(asked[key]) for key in ("intent", "metric", "scope", "grain", "filters")) + f" {marks[first]}→{marks[last]}"
        if asked["intent"] == "filter_metric":
            rows = Truth(data, marks[first], marks[last], asked["filters"].get("channels"), asked["filters"].get("exclude_channels")).rows(asked["metric"], asked["scope"] == "channel")
        else:
            rows = {}
        result["asked"] += 1
        try:
            built = build_query_plan(_analysis(asked, rows), validator=AnyQuery(), max_rows_scanned=10**9)
            if built.plan is None:
                result["refused"][built.error.message[:70] if built.error else "?"] += 1
                continue
            draft = builder.build(built.plan, execute_plan(built.plan, built.bindings, connector))
            wrong = check(asked, draft, data)
            for gate in (validate_artifacts(built.plan, draft.evidence), _ground_edited_summary(draft.summary_text or "", draft, built.plan)):
                if not gate.passed:  # the Analyst could never send this report on
                    wrong.append(f"Gate 2 từ chối báo cáo app tự viết: {gate.code} {gate.detail}")
        except Exception as exc:  # a crash is a finding, not the end of the audit
            result["crash"].append({"question": name, "error": f"{type(exc).__name__}: {str(exc)[:200]}"})
            continue
        if wrong:
            result["wrong"].append({"question": name, "differs": wrong[:3]})
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--datasets", type=int, default=30, help="how many datasets; number 0 is the seed in db/")
    parser.add_argument("--seed", type=int, default=1, help="another seed gives other random datasets")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--messy", action="store_true", help="ugly campaign names and ids, refunds above the order value")
    parser.add_argument("--break-it", action="store_true", help="put known mistakes into the SQL, each must be noticed")
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--note", default="")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    print(f"numbers audit · commit {commit} · {args.datasets} datasets · seed {args.seed}{' · messy' if args.messy else ''} · {args.note}")
    started = time.perf_counter()
    jobs = [(number, args.seed, mistake, 1, args.messy) for mistake in (MISTAKES if args.break_it else [None]) for number in range(args.datasets)]
    with ProcessPoolExecutor(args.workers) as pool:
        results = list(pool.map(run_dataset, *zip(*jobs, strict=True)))
    if args.break_it:
        silent = 0
        for mistake in MISTAKES:
            mine = [result for job, result in zip(jobs, results, strict=True) if job[2] == mistake]
            hits, blocked = (sum(len(result[key]) for result in mine) for key in ("wrong", "crash"))
            silent += hits + blocked == 0
            print(f"{'BẮT ĐƯỢC' if hits + blocked else 'IM LẶNG '} {mistake}: {hits} báo cáo sai, {blocked} lần app tự chặn")
        print(f"{len(MISTAKES) - silent}/{len(MISTAKES)} lỗi cài vào bị bắt · {time.perf_counter() - started:.0f}s")
        return int(silent > 0)
    asked, wrong, crash = (sum(result["asked"] for result in results), [w for r in results for w in r["wrong"]], [c for r in results for c in r["crash"]])
    refused = sum((result["refused"] for result in results), Counter())
    for item in (*crash[:12], *wrong[:12]):
        print("  ", json.dumps(item, ensure_ascii=False)[:420])
    print(f"{asked} báo cáo · sai số {len(wrong)} · sập {len(crash)} · từ chối {sum(refused.values())} {dict(refused)} · {time.perf_counter() - started:.0f}s")
    if args.output:
        args.output.write_text(json.dumps({"commit": commit, "seed": args.seed, "datasets": args.datasets, "note": args.note, "asked": asked,
                                           "wrong": wrong, "crash": crash, "refused": refused}, ensure_ascii=False, indent=1), encoding="utf-8")
    return int(bool(wrong or crash))


if __name__ == "__main__":
    raise SystemExit(main())
