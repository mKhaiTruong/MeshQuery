"""Read-only source comparison for the captured October 2026 UC03 draft."""
import json
from decimal import Decimal
from pathlib import Path
from statistics import median

from sqlalchemy import text

from src.agents.query_registry import Domain
from src.services.db_connectors import ConnectorRegistry


MARKETING_SQL = """
SELECT c.campaign_id, c.campaign_name, c.channel,
       SUM(s.spend) AS ad_spend, SUM(s.attributed_revenue) AS attributed_revenue
FROM campaigns c JOIN ad_spend s USING (campaign_id)
WHERE s.spend_date >= DATE '2026-10-01' AND s.spend_date < DATE '2026-11-01'
GROUP BY c.campaign_id, c.campaign_name, c.channel
ORDER BY c.campaign_id
"""
SALES_SQL = """
SELECT a.campaign_id,
       SUM(a.credit_weight * (o.gross_amount - o.discount_amount - COALESCE((
           SELECT SUM(r.refund_amount)
           FROM refunds r
           WHERE r.order_id = o.order_id AND r.refunded_at >= o.order_date
             AND r.refunded_at < o.order_date + 30
             AND r.refunded_at <= DATE '2026-12-05'
       ), 0))) AS reconciled_revenue
FROM orders o JOIN order_attribution a USING (order_id)
WHERE o.order_status = 'completed'
  AND o.order_date >= DATE '2026-10-01' AND o.order_date < DATE '2026-11-01'
GROUP BY a.campaign_id
ORDER BY a.campaign_id
"""

folder = Path(__file__).resolve().parent
bundle = json.loads((folder / "actual_output.json").read_text(encoding="utf-8-sig"))
capture = bundle["du_lieu_theo_file_nguon"]["TC01_happy_path/rerun_01/after_gate1_response.json"]
draft = capture["draft_report"]
evidence = draft["evidence"]
with ConnectorRegistry() as registry:
    source = {}
    for domain, sql in ((Domain.MARKETING, MARKETING_SQL), (Domain.SALES, SALES_SQL)):
        with registry.engine(domain).connect() as connection:
            if connection.scalar(text("SHOW transaction_read_only")) != "on":
                raise RuntimeError("Expected a read-only PostgreSQL transaction")
            source[domain.value] = [dict(row) for row in connection.execute(text(sql)).mappings()]

period = "2026-10"
ratio = Decimal("0.7")
midpoint = median(row["attributed_revenue"] / row["ad_spend"] for row in source["marketing"])
sales = {row["campaign_id"]: row["reconciled_revenue"] for row in source["sales"]}
expected = []
for row in source["marketing"]:
    spend = row["ad_spend"]
    revenue = sales.get(row["campaign_id"], Decimal(0))
    reported = row["attributed_revenue"] / spend
    reconciled = revenue / spend
    high = reported >= midpoint
    low = reconciled < ratio * reported
    expected.append(dict(row, period=period, currency="VND", reconciled_revenue=revenue,
                         reported_roas=reported, reconciled_roas=reconciled,
                         reported_high=high, reconciled_low=low, flagged=high and low))

differences = []
actual_domains = {entry["domain"]: entry for entry in evidence["domain_results"]}
for domain, rows in source.items():
    domain_result = actual_domains[domain]
    actual = [dict(zip(domain_result["columns"], row, strict=True)) for row in domain_result["rows"]]
    reference = [dict(row, period=period) for row in rows]
    for row in actual:
        for field in ("ad_spend", "attributed_revenue", "reconciled_revenue"):
            if field in row:
                row[field] = Decimal(row[field])
    if domain_result["status"] != "ok" or sorted(actual, key=lambda r: r["campaign_id"]) != reference:
        differences.append(f"{domain} DomainResult differs from source")

actual_rows = {row["campaign_id"]: row for row in evidence["rows"]}
if set(actual_rows) != {row["campaign_id"] for row in expected}:
    differences.append("Reconciled campaign set differs from Marketing")
for row in expected:
    campaign = row["campaign_id"]
    for field, wanted in row.items():
        actual = actual_rows.get(campaign, {}).get(field)
        if isinstance(wanted, Decimal) and actual is not None:
            tolerance = Decimal("1e-12") if field.endswith("_roas") else Decimal(0)
            matches = abs(Decimal(str(actual)) - wanted) <= tolerance
        else:
            matches = actual == wanted
        if not matches:
            differences.append(f"{campaign}.{field}: expected {wanted}, got {actual}")

threshold = {"reported_roas_median": float(midpoint), "low_ratio": float(ratio),
             "campaigns_with_spend": len(expected)}
if evidence["thresholds"] != {period: threshold} or evidence["checks"]["grain"] != "pass":
    differences.append("Reconciliation thresholds or grain check differ")
flagged = [row["campaign_id"] for row in expected if row["flagged"]]
summary = draft["summary_text"] or ""
if flagged != ["tt_awareness"] or "TikTok Awareness (tt_awareness): Reported ROAS 6.5, Reconciled ROAS 2.6." not in summary:
    differences.append("Draft summary differs from independently computed flagged campaign")

result = {
    "ticket_id": capture["ticket"]["ticket_id"],
    "queries": {"marketing": MARKETING_SQL.strip(), "sales": SALES_SQL.strip()},
    "source_rows": source,
    "independent_reconciliation": expected,
    "thresholds": threshold,
    "flagged": flagged,
    "differences": differences,
    "comparison": "FAIL" if differences else "PASS",
}
(folder / "source_comparison.json").write_text(json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8")
print(result["comparison"], differences, "flagged:", flagged)
raise SystemExit(bool(differences))
