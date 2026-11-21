# UC03 golden SQL

`uc03_cases.yaml` records independent expected values for the October 2026
seed, both with all channels and with only `facebook`. `sql/mkt_spend_by_campaign.sql` and
`sql/sales_net_sales_by_campaign_linear.sql` are the versioned template files
listed in `catalog/template_manifest.yaml`.
Use `--json` to see two real contract-shaped `DomainResult` objects with
`q_mkt_1` and `q_sales_1` query IDs for the dev-only Demo 1 handoff.

Run `scripts/run_golden_sql.py` after starting both databases. The runner
executes one parameterized SELECT per domain through `ConnectorRegistry`,
compares exact domain rows, checks unique `(period, campaign_id)` keys, and
checks a Marketing-left-join projection and unmatched Sales rows. It also
queries Sales for orders whose attribution weights do not sum to 1 or are not
equal across touched campaigns; either case fails the run. The join
projection is golden verification, not the production reconciliation engine.

October expected Sales totals (VND): `fb_ret=1,400,000,000`,
`gg_brand=1,190,000,000`, `tt_awareness=520,000,000`, and
`email_organic=150,000,000` (unmatched, excluded from ROAS).
`fb_prospect` has Marketing spend and no completed Sales order, hence zero
reconciled revenue. No completed order is multiplied by the number of touched
campaigns because weights sum to one and refunds are grouped by order first.
