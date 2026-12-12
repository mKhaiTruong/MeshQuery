# Marketing data product contract (proposed v1)

- Owner: Marketing business owner pending team assignment; implementation: C.
- Source: PostgreSQL database `marketing`, reader `marketing_reader` with
  `SELECT` on public tables only.
- Tables: `campaigns(campaign_id, campaign_name, channel)` and
  `ad_spend(spend_id, spend_date, campaign_id, spend, attributed_revenue)`.
- `campaign_id` is the shared business key. `campaigns` owns the name and
  channel dimension; Sales stores references to this ID without a cross-DB FK.
- Money is VND. `spend_date` is the reporting date. The query aggregates to
  exactly one row per `period × campaign_id` and returns `ad_spend = SUM(spend)`
  and `attributed_revenue = SUM(attributed_revenue)`.
- Template parameters `period_start` and `period_end` select a half-open date
  range. Optional `channels` filters `campaigns.channel`; null includes all
  channels. Sales remains unfiltered and falls out through the Marketing-led join.
- `reported_roas = attributed_revenue / ad_spend` is computed downstream in
  code. A zero denominator yields null, never an invented ratio.
- Quality: primary keys and nonnegative values are constrained in SQL; the
  golden case checks four October spend campaigns and stable campaign labels.
- Access and versioning: only the read-only connector queries the source;
  SQL template `mkt_spend_by_campaign` v1 is in the manifest, proposed for
  business owner review. Schema changes require a contract/manifest update.
- Lineage: the approved `PreparedQuery` carries the template ID/version,
  `query_id`, reporting period and parameters. The Marketing `DomainResult`
  retains `query_id` and the source aggregate values; the published report
  exposes Marketing tables and metric definition through `SourceRef`.
  See [UC03 lineage review](../docs/data_lineage_contract.md) for the
  distinction between Analyst evidence and Manager-visible metadata.
