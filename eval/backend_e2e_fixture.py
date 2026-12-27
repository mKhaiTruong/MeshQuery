"""Versioned fixture, local SQL adapter and independent arithmetic oracle."""

import json
import operator
import re
import sqlite3
from collections import defaultdict
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from time import perf_counter

from src.services.db_connectors import ConnectorError, QueryResult

FIXTURE_VERSION = "data08-e2e-v1"
CAMPAIGNS = (
    ("fb_a", "Fixture Facebook A", "facebook"),
    ("fb_b", "Fixture Facebook B", "facebook"),
    ("gg_a", "Fixture Google", "google"),
    ("tt_a", "Fixture TikTok", "tiktok"),
    ("em_a", "Fixture Email", "email"),
)
SCHEMA = {
    "campaigns": "campaign_id TEXT PRIMARY KEY, campaign_name TEXT, channel TEXT",
    "ad_spend": "spend_id INTEGER PRIMARY KEY, spend_date TEXT, campaign_id TEXT, spend INTEGER, attributed_revenue INTEGER",
    "orders": "order_id INTEGER PRIMARY KEY, order_date TEXT, order_status TEXT, gross_amount INTEGER, discount_amount INTEGER",
    "refunds": "refund_id INTEGER PRIMARY KEY, order_id INTEGER, refunded_at TEXT, refund_amount INTEGER",
    "order_attribution": "order_id INTEGER, campaign_id TEXT, credit_weight REAL",
}


def fixture_rows():
    data = {table: [] for table in SCHEMA}
    data["campaigns"].extend(CAMPAIGNS)
    start = date(2026, 8, 1)
    for day in range(122):
        when = start + timedelta(days=day)
        for index, (campaign, _, _) in enumerate(CAMPAIGNS):
            key = day * 10 + index
            spend = 0 if index == 4 else (4 + index + day % 5) * 1_000_000
            data["ad_spend"].append((key, when.isoformat(), campaign, spend, spend * (2 + index)))
            if index == 3:  # Marketing-only campaign.
                continue
            status = "cancelled" if day % 17 == 0 else "completed"
            data["orders"].append((key, when.isoformat(), status, (9 + index + day % 7) * 1_000_000, 1_000_000))
            data["order_attribution"].extend([(key, campaign, 0.5), (key, "sales_only", 0.5)])
            if day % 7 == 0:
                for offset in (0, 29, 30):
                    data["refunds"].append((key * 100 + offset, key, (when + timedelta(days=offset)).isoformat(), 500_000))
    return data


def _to_char(value, pattern):
    parsed = date.fromisoformat(value)
    if pattern == "YYYY-MM":
        return value[:7]
    year, week, _ = parsed.isocalendar()
    if pattern != 'IYYY-"W"IW':
        raise ValueError("Unsupported fixture date format")
    return f"{year}-W{week:02}"


class FixtureConnector:
    """Run emitted SQL in per-domain SQLite databases with a narrow PostgreSQL dialect shim."""

    def __init__(self):
        fixture = fixture_rows()
        self.databases = {}
        self.executions = []
        for domain, tables in {
            "marketing": ("campaigns", "ad_spend"),
            "sales": ("orders", "refunds", "order_attribution"),
        }.items():
            db = sqlite3.connect(":memory:", check_same_thread=False)
            self.databases[domain] = db
            db.create_function("to_char", 2, _to_char)
            for table in tables:
                db.execute(f"CREATE TABLE {table} ({SCHEMA[table]})")
                marks = ", ".join("?" for _ in fixture[table][0])
                db.executemany(f"INSERT INTO {table} VALUES ({marks})", fixture[table])
            db.commit()
            db.execute("PRAGMA query_only = ON")

    def close(self):
        for db in self.databases.values():
            db.close()

    def run_query(self, domain, sql, *, params=None):
        start = perf_counter()
        sql = re.sub(r"= ANY\(CAST\(:(\w+) AS text\[\]\)\)", r"IN (SELECT value FROM json_each(:\1))", sql)
        sql = re.sub(r"<> ALL\(CAST\(:(\w+) AS text\[\]\)\)", r"NOT IN (SELECT value FROM json_each(:\1))", sql)
        sql = re.sub(r"CAST\(:(\w+) AS text\[\]\)", r":\1", sql)
        sql = re.sub(r"(\w+\.\w+) \+ INTERVAL '30 days'", r"date(\1, '+30 days')", sql)
        bound = {
            key: json.dumps(value) if isinstance(value, list) else value.isoformat() if isinstance(value, date) else value
            for key, value in (params or {}).items()
        }
        try:
            cursor = self.databases[domain].execute(sql, bound)
            columns = [column[0] for column in cursor.description]
            rows = [dict(zip(columns, row, strict=True)) for row in cursor.fetchall()]
        except sqlite3.Error as exc:
            self.executions.append({"domain": domain, "status": "source_error", "detail": str(exc),
                                    "elapsed_ms": (perf_counter() - start) * 1000})
            raise ConnectorError(str(exc)) from exc
        elapsed = (perf_counter() - start) * 1000
        self.executions.append({"domain": domain, "status": "ok", "elapsed_ms": elapsed})
        return QueryResult(domain, columns, rows, len(rows), elapsed)


def source_truth(queries):
    """Aggregate source facts directly from fixture records, without running runtime SQL."""
    fixture = fixture_rows()
    orders = {record[0]: record[1:] for record in fixture["orders"]}
    campaigns = {key: (name, channel) for key, name, channel in CAMPAIGNS}
    refunds = defaultdict(list)
    for _, key, refunded, amount in fixture["refunds"]:
        refunds[key].append((refunded, amount))
    output = {}
    for query in queries:
        binding = query["bindings"]
        start, end = binding["period_start"], binding["period_end"]
        period = query["period"]
        summed = defaultdict(lambda: [0, 0])
        if query["domain"] == "marketing":
            for _, when, campaign, spend, revenue in fixture["ad_spend"]:
                channel = campaigns[campaign][1]
                if start <= when < end and (not binding.get("channels") or channel in binding["channels"]):
                    if channel not in (binding.get("exclude_channels") or []):
                        summed[campaign][0] += spend
                        summed[campaign][1] += revenue
            rows = [
                dict(period=period, campaign_id=key, campaign_name=campaigns[key][0], channel=campaigns[key][1],
                     ad_spend=spend, attributed_revenue=revenue)
                for key, (spend, revenue) in sorted(summed.items())
            ]
        else:
            sales = defaultdict(Decimal)
            for key, campaign, credit in fixture["order_attribution"]:
                when, status, gross, discount = orders[key]
                if status != "completed" or not start <= when < end:
                    continue
                limit = (date.fromisoformat(when) + timedelta(days=30)).isoformat()
                refund = sum(amount for refunded, amount in refunds[key]
                             if when <= refunded < limit and refunded <= binding["as_of_date"])
                sales[campaign] += (gross - discount - refund) * Decimal(str(credit))
            rows = [
                dict(period=period, campaign_id=key, reconciled_revenue=amount)
                for key, amount in sorted(sales.items())
            ]
        output[query["query_id"]] = {"domain": query["domain"], "rows": rows}
    return output


def values_by_period(raw):
    data = defaultdict(lambda: {"marketing": {}, "sales": {}})
    for query in raw.values():
        for row in query["rows"]:
            data[row["period"]][query["domain"]][row["campaign_id"]] = row
    return data


def ratio(numerator, spend, *, rounded=False):
    if not spend:
        return None
    value = Decimal(numerator) / Decimal(spend)
    return value.quantize(Decimal(".01"), rounding=ROUND_HALF_UP) if rounded else value


def metric_rows(data, metric):
    marketing, sales = data["marketing"], data["sales"]
    keys = sales if metric == "reconciled_revenue" else marketing
    rows = []
    for key in sorted(keys):
        mkt = marketing.get(key, {})
        net = sales.get(key, {}).get("reconciled_revenue", 0)
        values = {**mkt, "reconciled_revenue": net}
        if metric.endswith("_roas"):
            revenue = values["attributed_revenue"] if metric == "reported_roas" else net
            values[metric] = ratio(revenue, mkt["ad_spend"], rounded=True)
        rows.append(dict(campaign_id=key, campaign_name=mkt.get("campaign_name"), channel=mkt.get("channel"),
                         value=values[metric]))
    return rows


def merged_periods(periods):
    merged = {"marketing": {}, "sales": {}}
    for data in periods:
        for domain, groups in data.items():
            for key, row in groups.items():
                prior = merged[domain].setdefault(key, {**row, **{k: 0 for k in row if k.endswith("revenue") or k == "ad_spend"}})
                for name in ("ad_spend", "attributed_revenue", "reconciled_revenue"):
                    if name in row:
                        prior[name] += row[name]
    return merged


def total_metric(data, metric):
    if not metric.endswith("_roas"):
        return sum(row["value"] for row in metric_rows(data, metric))
    marketing = data["marketing"]
    if metric == "reported_roas":
        numerator = sum(row["attributed_revenue"] for row in marketing.values())
    else:
        numerator = sum(data["sales"].get(key, {}).get("reconciled_revenue", 0) for key in marketing)
    return ratio(numerator, sum(row["ad_spend"] for row in marketing.values()), rounded=True)


THRESHOLD = {"gt": operator.gt, "gte": operator.ge, "lt": operator.lt, "lte": operator.le, "eq": operator.eq}


def _reconciled(plan, data, args, *, uc03):
    rows = []
    thresholds = {} if uc03 else None
    for period, source in sorted(data.items()):
        period_rows = []
        for key, marketing in sorted(source["marketing"].items()):
            spend = marketing["ad_spend"]
            reported = marketing["attributed_revenue"]
            net = source["sales"].get(key, {}).get("reconciled_revenue", 0)
            period_rows.append({**marketing, "currency": "VND", "reconciled_revenue": net,
                                "reported_roas": ratio(reported, spend), "reconciled_roas": ratio(net, spend),
                                "reported_high": None, "reconciled_low": None, "flagged": None})
        if uc03:
            eligible = [row["reported_roas"] for row in period_rows if row["ad_spend"]]
            midpoint = median(eligible) if eligible else None
            low = Decimal(str(plan["params"]["low_ratio"]))
            if eligible:
                thresholds[period] = dict(reported_roas_median=midpoint, low_ratio=low, campaigns_with_spend=len(eligible))
            for row in period_rows:
                spend = row["ad_spend"]
                high = bool(spend and row["reported_roas"] >= midpoint)
                below = bool(spend and row["reconciled_revenue"] < low * row["attributed_revenue"])
                row.update(reported_high=high, reconciled_low=below, flagged=high and below)
        rows.extend(period_rows)
    comparisons = None
    if not uc03:
        indexed = {(row["period"], row["campaign_id"]): row for row in rows}
        comparisons = []
        for campaign in sorted({row["campaign_id"] for row in rows}):
            for metric in args["metrics"]:
                base = indexed.get((args["base"], campaign), {}).get(metric)
                target = indexed.get((args["target"], campaign), {}).get(metric)
                comparisons.append(dict(
                    campaign_id=campaign, metric=metric, base_period=args["base"], target_period=args["target"],
                    base_value=base, target_value=target, diff=target - base if None not in (target, base) else None,
                ))
    return {"rows": rows, "thresholds": thresholds, "comparisons": comparisons}


def report_truth(plan, raw):
    data = values_by_period(raw)
    operation = plan["operations"][-1]
    intent, args = operation["op"], operation["args"]
    facts = dict(rows=[], thresholds=None, comparisons=None, metric_table=None, trend_table=None)
    if intent == "flag_roas_gap" or (intent == "compare_period" and len(plan["domains"]) == 2):
        facts.update(_reconciled(plan, data, args, uc03=intent == "flag_roas_gap"))
    if intent == "compare_period" and len(plan["domains"]) == 1 and len(args["metrics"]) == 1:
        intent, args = "trend_analysis", {"metric": args["metrics"][0], "periods": sorted([args["base"], args["target"]])}
    if intent in {"compare_period", "flag_roas_gap"}:
        return facts
    metric = args["metric"]
    unit = "ratio" if metric.endswith("_roas") else "VND"
    if intent == "trend_analysis":
        periods = args["periods"]
        rows = {}
        for index, period in enumerate(periods):
            for row in metric_rows(data[period], metric):
                row = dict(row)
                value = row.pop("value")
                entry = rows.setdefault(row["campaign_id"], {**row, "values": [None] * len(periods)})
                entry["values"][index] = value
        facts["trend_table"] = dict(metric=metric, unit=unit, periods=periods, group="campaign",
                                    rows=[rows[key] for key in sorted(rows)],
                                    totals=[total_metric(data[p], metric) for p in periods])
        return facts
    merged = merged_periods(data.values())
    rows = metric_rows(merged, metric)
    if intent in {"rank_metric", "filter_metric"}:
        rows = [row for row in rows if row["value"] is not None]
        if intent == "filter_metric":
            check = THRESHOLD[args["operator"]]
            rows = [row for row in rows if check(row["value"], Decimal(args["value"]))]
        sign = 1 if args.get("direction") == "asc" else -1
        rows.sort(key=lambda row: (sign * row["value"], row["campaign_id"]))
        rows = rows[:args.get("limit", len(rows))]
    # One number asked → the table carries it; no case splits by channel or takes a campaign out of the total.
    total = total_metric(merged, metric) if args.get("scope") == "total" else None
    facts["metric_table"] = dict(metric=metric, unit=unit, period=args.get("period", plan["queries"][0]["period"]), rows=rows,
                                 total=total, group="campaign", adjustment=None)
    return facts
