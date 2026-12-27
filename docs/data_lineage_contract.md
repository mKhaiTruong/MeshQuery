# UC03 data lineage and semantic contract review

Status: implementation mapping on `develop` as of 25/11/2026. Business owners
and template approval remain pending in `catalog/data_products.yaml` and
`catalog/template_manifest.yaml`; this document does not approve them.

## Trace a reported value

| Step | Existing artifact | Fields to follow |
| --- | --- | --- |
| Approved query | `QueryPlan.queries[]` | `query_id`, `domain`, `period`, `template_id`, `template_version`, `sql`; `QueryPlan.params` holds the reporting interval, `grain`, `channels`, and `as_of_date` |
| Executed source | `EvidenceBundle.domain_results[]` | Match `query_id` and `domain` to the approved query; `columns` and `rows` retain the returned source values |
| Reconciliation | `EvidenceBundle.rows[]` | Match `period × campaign_id` to source rows. Marketing supplies `ad_spend` and `attributed_revenue`; Sales supplies `reconciled_revenue` after its own aggregation |
| Published report | `PublishedReport.rows[]` and `sources[]` | Rows retain the KPI values; each `SourceRef` names `domain`, `tables`, `metric_definition`, and `template_id` |

For example, a reported `reconciled_roas` for campaign `tt_awareness` in
`2026-10` is `reconciled_revenue / ad_spend` from the Sales and Marketing source
rows with that same `(period, campaign_id)`. The evidence also retains a
Sales-only campaign in `domain_results`, even though it has no Marketing-led
ROAS row. Use `query_id` to identify which query produced each source result;
do not infer the source from array position.

The published Manager view does **not** contain `query_id`, `template_version`,
bound SQL parameter values, or raw `DomainResult` rows. Those remain in the
Analyst's plan/evidence. `SourceRef` also does not contain `period`. Therefore
the current public report exposes source metadata and KPI rows, but not a
complete query-to-input lineage record by itself. Adding public fields needs
an A/B/C API contract decision; do not silently add them to `PublishedReport`.

## Semantic agreement already represented in code

| Item | Marketing | Sales | Reconciliation |
| --- | --- | --- | --- |
| Period | `spend_date` in `[period_start, period_end)` | `order_date` in the same half-open interval; refunds observed through `as_of_date` | `period` is `YYYY-MM` or ISO `YYYY-Www`, according to `grain` |
| Key | `campaign_id` from `campaigns` | `campaign_id` from `order_attribution` | Join on `period × campaign_id`; `campaign_name` and `channel` are Marketing attributes, not join keys |
| Revenue | `attributed_revenue = SUM(ad_spend.attributed_revenue)` | `reconciled_revenue = SUM((gross_amount − discount_amount − refund_30d) × credit_weight)` for completed orders | `reported_roas = attributed_revenue / ad_spend`; `reconciled_roas = reconciled_revenue / ad_spend` |
| Missing side | A Marketing campaign can lack Sales | Sales-only campaigns can occur | Marketing left join: missing Sales becomes revenue `0`; Sales-only stays in raw evidence, has no ROAS row, and the report text says how much it is |

Both source products declare VND. A zero `ad_spend` produces `null` for both
ROAS values and is excluded from the median; a `null` numeric source value
fails the grain check. The source SQL aggregates refunds by order before
applying Linear attribution weights. These rules are defined by
`catalog/{marketing,sales}_contract.md`, `catalog/template_manifest.yaml`,
`golden/sql/*.sql`, and `docs/api_contract.md` §1/§5.

## Verification and decisions still needed

- Offline golden and reconciliation tests check the two domain outputs, join,
  ratios, missing-side behavior, and source metadata. They do not establish
  that live PostgreSQL queries succeeded in the current environment.
- The business owners for Marketing and Sales and the SQL templates still have
  `proposed` status. Obtain team/domain-owner approval before marking the
  semantic contract final.
- Agree with A/B whether Gate 3 requires the Manager's published report itself
  to expose period, query identity, version, and input values, or whether
  Analyst-only plan/evidence plus report metadata is the intended lineage.
- Run `scripts/run_golden_sql.py` against both seeded PostgreSQL databases and
  retain the output as separate live evidence.
