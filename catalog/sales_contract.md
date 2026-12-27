# Sales data product contract (proposed v1)

- Owner: Sales business owner pending team assignment; implementation: C.
- Source: PostgreSQL database `sales`, reader `sales_reader` with `SELECT`
  on public tables only.
- Tables: `orders(order_id, order_date, order_status, gross_amount,
  discount_amount)`, `refunds(refund_id, order_id, refunded_at,
  refund_amount)`, and `order_attribution(order_id, campaign_id,
  credit_weight)`.
- Money is VND. Only `completed` orders count. `order_date` determines the
  reporting period. `net_sales = gross_amount - discount_amount - refund_30d`.
  `refund_30d` sums refunds from order date (inclusive) to order date + 30
  days (exclusive), observed no later than the bound `as_of_date`.
- Attribution is Linear: each touched campaign receives `credit_weight` of
  an order's Net Sales and all weights per order sum to 1. Aggregate refunds
  by `order_id` before joining attribution to prevent double counting.
- The query returns one row per `period × campaign_id` with
  `reconciled_revenue = SUM(net_sales × credit_weight)`. Sales-only campaigns
  are visible in source results but excluded from the Marketing-led ROAS join.
- Quality: SQL constraints cover primary keys, FKs within Sales, nonnegative
  amounts and individual weights. A multi-row sum-to-one check and golden
  numbers cover whole-order weights; the runtime quality gate is MVP3.
- Access and versioning: template `sales_net_sales_by_campaign_linear` v1 is
  in the manifest, proposed for business owner review. Schema or metric rule
  changes require contract/manifest revision.
- Lineage: the approved `PreparedQuery` records the template ID/version,
  `query_id`, reporting period and `as_of_date`; the Sales `DomainResult`
  retains its source aggregate values. A Sales-only campaign stays in raw
  evidence and has no Marketing-led ROAS row. A report with Reconciled ROAS says
  in its text how much revenue that leaves out and from which sources, unless the
  question filters channels (Sales rows carry no channel).
  See [UC03 lineage review](../docs/data_lineage_contract.md).
