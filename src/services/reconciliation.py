"""Member C: approved DomainResults → EvidenceBundle (API contract §1, §5).

Linear attribution/refund aggregation belongs to Sales SQL, never to this engine.
Unmatched Sales rows remain inspectable in domain_results; the public evidence
schema has no extra unmatched/coverage fields, so no new API fields are invented.
"""

from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from math import isfinite
from statistics import median

import duckdb

from src.agents.query_registry import Domain
from src.models.schemas import Comparison, DomainResult, EvidenceBundle, EvidenceRow, QueryPlan, Threshold
from src.services.report_builder import _check_matches_plan

MKT_COLUMNS = ("period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue")
SALES_COLUMNS = ("period", "campaign_id", "reconciled_revenue")


def _money(value: object) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise ValueError("invalid numeric result")
    try:
        number = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid numeric result") from exc
    if not number.is_finite() or not isfinite(float(number)):
        raise ValueError("non-finite numeric result")
    return number


class ReconciliationEngine:
    """Join already-aggregated results; derive ratios/flags only by code."""

    def reconcile(self, plan: QueryPlan, domain_results: Sequence[DomainResult]) -> EvidenceBundle:
        _check_matches_plan(plan, domain_results)
        failed = EvidenceBundle(
            plan_revision=plan.revision, domain_results=list(domain_results), rows=[],
            checks={"grain": "fail", "number": "skipped"},
        )
        # Both seeded products declare VND; there is no runtime currency column
        # in DomainResult. Reject another requested currency rather than relabel it.
        if plan.params.currency != "VND":
            return failed
        marketing, sales = [], []
        seen = set()
        period_by_query = {query.query_id: query.period for query in plan.queries}
        domain_periods = set()
        try:
            for result in domain_results:
                domain_period = (result.domain, period_by_query[result.query_id])
                if result.status != "ok" or domain_period in domain_periods:
                    return failed
                domain_periods.add(domain_period)
                columns = MKT_COLUMNS if result.domain == Domain.MARKETING else SALES_COLUMNS
                if len(set(result.columns)) != len(result.columns) or not set(columns) <= set(result.columns):
                    return failed
                for values in result.rows:
                    row = dict(zip(result.columns, values, strict=True))
                    key = (result.domain, row["period"], row["campaign_id"])
                    if row["period"] != period_by_query[result.query_id] or key in seen:
                        return failed
                    if not isinstance(row["campaign_id"], str) or not row["campaign_id"].strip():
                        return failed
                    seen.add(key)
                    if result.domain == Domain.MARKETING:
                        if any(not isinstance(row[name], str) or not row[name].strip() for name in ("campaign_name", "channel")):
                            return failed
                        if plan.params.channels and row["channel"] not in plan.params.channels:
                            return failed
                        if plan.params.exclude_channels and row["channel"] in plan.params.exclude_channels:
                            return failed
                        spend, revenue = _money(row["ad_spend"]), _money(row["attributed_revenue"])
                        if spend < 0:
                            return failed
                        marketing.append((*[row[name] for name in MKT_COLUMNS[:4]], spend, revenue))
                    else:
                        sales.append((row["period"], row["campaign_id"], _money(row["reconciled_revenue"])))
            periods = {query.period for query in plan.queries}
            if any((domain, period) not in domain_periods for domain in plan.domains for period in periods):
                return failed
        except (ValueError, TypeError, KeyError, OverflowError):
            return failed

        # Fixed internal SQL, no user identifiers/SQL interpolated. Each invocation
        # owns its in-memory connection, including empty-result executions.
        with duckdb.connect(":memory:") as connection:
            connection.execute("CREATE TABLE marketing(period VARCHAR, campaign_id VARCHAR, campaign_name VARCHAR, channel VARCHAR, ad_spend VARCHAR, attributed_revenue VARCHAR)")
            connection.execute("CREATE TABLE sales(period VARCHAR, campaign_id VARCHAR, reconciled_revenue VARCHAR)")
            if marketing:
                connection.executemany("INSERT INTO marketing VALUES (?, ?, ?, ?, ?, ?)", marketing)
            if sales:
                connection.executemany("INSERT INTO sales VALUES (?, ?, ?)", sales)
            joined = connection.execute("""
                SELECT m.*, COALESCE(s.reconciled_revenue, '0') AS reconciled_revenue
                FROM marketing m LEFT JOIN sales s USING (period, campaign_id)
                ORDER BY m.period, m.campaign_id
            """).fetchall()
        rows = []
        amounts = {}
        for period, campaign, name, channel, spend, reported, reconciled in joined:
            spend, reported, reconciled = _money(spend), _money(reported), _money(reconciled)
            amounts[(period, campaign)] = (spend, reported, reconciled)
            rows.append(EvidenceRow(
                period=period, campaign_id=campaign, campaign_name=name, channel=channel,
                ad_spend=spend, attributed_revenue=reported, reconciled_revenue=reconciled,
                reported_roas=float(_money(reported) / _money(spend)) if spend > 0 else None,
                reconciled_roas=float(_money(reconciled) / _money(spend)) if spend > 0 else None,
                currency=plan.params.currency,
            ))
            if any(value is not None and not isfinite(value) for value in (rows[-1].reported_roas, rows[-1].reconciled_roas)):
                return failed
        thresholds = None
        if any(operation.op == "flag_roas_gap" for operation in plan.operations):
            thresholds = {}
            ratio = Decimal(str(plan.params.low_ratio if plan.params.low_ratio is not None else 0.7))
            for period in sorted(periods):
                group = [row for row in rows if row.period == period]
                eligible = [row for row in group if row.ad_spend > 0]
                if not eligible:
                    # Threshold model requires a number; no synthetic median for
                    # an empty eligible population. Omit this period's threshold.
                    for row in group:
                        row.reported_high = row.reconciled_low = row.flagged = False
                    continue
                midpoint = median([amounts[(row.period, row.campaign_id)][1] / amounts[(row.period, row.campaign_id)][0] for row in eligible])
                thresholds[period] = Threshold(
                    reported_roas_median=float(midpoint), low_ratio=float(ratio), campaigns_with_spend=len(eligible),
                )
                for row in group:
                    spend, reported, reconciled = amounts[(row.period, row.campaign_id)]
                    row.reported_high = spend > 0 and reported / spend >= midpoint
                    # Same denominator: compare revenues using Decimal to preserve
                    # the strict < boundary (equality at 0.7 is not flagged).
                    row.reconciled_low = spend > 0 and reconciled < ratio * reported
                    row.flagged = row.reported_high and row.reconciled_low
        comparisons = None
        for operation in plan.operations:
            if operation.op != "compare_period":
                continue
            comparisons = []
            base, target = operation.args["base"], operation.args["target"]
            indexed = {(row.period, row.campaign_id): row for row in rows}
            for campaign in sorted({row.campaign_id for row in rows if row.period in (base, target)}):
                for metric in operation.args.get("metrics", [name for name in plan.metrics if name in EvidenceRow.model_fields]):
                    if metric not in {"ad_spend", "attributed_revenue", "reconciled_revenue", "reported_roas", "reconciled_roas"}:
                        raise ValueError(f"Unsupported comparison metric: {metric}")
                    before, after = indexed.get((base, campaign)), indexed.get((target, campaign))
                    b = getattr(before, metric) if before else None
                    t = getattr(after, metric) if after else None
                    comparisons.append(Comparison(
                        campaign_id=campaign, metric=metric, base_period=base, target_period=target,
                        base_value=b, target_value=t, diff=t - b if b is not None and t is not None else None,
                    ))
        return EvidenceBundle(
            plan_revision=plan.revision, domain_results=list(domain_results), rows=rows,
            thresholds=thresholds, comparisons=comparisons, checks={"grain": "pass", "number": "skipped"},
        )
