# DATA-08 MVP1 data decisions — proposed for team review

This is C's proposed v1 mapping for the 21/11 UC03 demo. Business owners B/A
should approve it before treating these definitions as a frozen product contract.

| Decision | MVP1 rule |
| --- | --- |
| Domains | Marketing and Sales use separate PostgreSQL databases and separate read-only identities. |
| Join grain | Each query returns one row per `period × campaign_id`; cross-domain join is a left join from Marketing after aggregation. |
| Period | `grain=month` uses `YYYY-MM`; `grain=week` uses ISO `IYYY-WIW`. Date ranges use inclusive start and exclusive end. |
| Date basis | Marketing uses `spend_date`; Sales uses `order_date`. Refunds count in the cohort of the original order. |
| Currency | All synthetic monetary fields use VND. There is no cross-currency conversion. |
| Attribution | Linear weights per order sum to 1. Sales `campaign_id` is a reference to the Marketing-owned campaign dimension, not a database foreign key across sources. |
| Net Sales | Completed orders only; `gross_amount - discount_amount - SUM(refund_amount)` for refunds on or after order date and before order date + 30 days, observed by `as_of_date`. Sum refunds by order before joining attribution. |
| Unmatched | Marketing spend without Sales orders has `reconciled_revenue=0`. Sales campaign without Marketing spend is reported as unmatched and excluded from ROAS. |
| Maturity | Seed `as_of_date=2026-12-05` makes October cohorts mature. Cohort-maturity flags are MVP3 work. |

UC03 uses [the two versioned templates](../catalog/template_manifest.yaml). The
sample SQL in `docs/api_contract.md` §6 proposes the column names; C adopts
`spend`, `attributed_revenue`, `gross_amount`, `discount_amount`, `refunded_at`,
and `credit_weight`. The SQL template binds dates and grain as typed parameters.
Version 1 is proposed for review; template changes after approval must bump
`template_version`.

The October seed has six campaigns, four with spend. `o2` and `o8` each touch
two campaigns. `o4` has two in-window refunds and one late refund; `o5` is
cancelled; `o6` is Sales-only organic attribution; `fb_prospect` has spend but
no completed order. Independent expected domain totals are recorded in
`golden/uc03_cases.yaml`.
