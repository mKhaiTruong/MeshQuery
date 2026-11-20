# DATA-08 UC03 databases (MVP1)

Marketing and Sales are separate PostgreSQL 16 databases. Their schema and
deterministic seed are in `db/marketing/init` and `db/sales/init`. Both use VND.
See [data decisions](data_decisions.md), the two
[data product contracts](../catalog/data_products.yaml), and the
[template manifest](../catalog/template_manifest.yaml).

## Start locally

Copy `.env.db.example` to the ignored `.env.db` and replace all four password
placeholders. If `.env.db` already exists from the old Car/Ride demo, add the
new `MARKETING_DB_*` and `SALES_DB_*` variables; do not commit credentials.
The source `.env` can remain for the app. In PowerShell:

```powershell
docker compose --env-file .env.db up -d marketing_db sales_db
docker compose --env-file .env.db ps
.\.venv\Scripts\python.exe scripts\run_golden_sql.py
```

Local connector ports are `localhost:5433` (Marketing) and `localhost:5434`
(Sales); inside Compose they are `marketing_db:5432` and `sales_db:5432`.
Each database gets its own read-only role. `docker compose up` without service
names also starts the backend if its `.env` is configured.

PostgreSQL init scripts run only on new volumes. The v2 Compose names are
`marketing_data_v2` and `sales_data_v2`; the old Car/Ride volumes are not
removed automatically. Never use `docker compose down -v` unless you intend
to delete all attached database data.

## Acceptance evidence

- `docker compose ... ps`: both DB health checks pass.
- `scripts/run_golden_sql.py`: UC03 domain totals and Marketing-left-join
  expectations pass against real DBs. `--json` shows rows and query timings.
- Both reader users can `SELECT` their own tables and cannot `INSERT` or
  `UPDATE`. Use the connection settings from `.env.db` for a manual role check.
- The seed has six campaign dimension rows, four October spend campaigns,
  two multi-touch orders (`o2`, `o8`), one cancelled order, two qualifying
  refunds on `o4`, a late refund to exclude, a Sales-only organic campaign,
  and a Marketing campaign without completed orders.

For Demo 1 (21/11), these are two real `DomainResult` sources. Planner,
Selector, API routing, reconciliation, and Gate approvals are owned by other
tasks/milestones; this data package does not claim those are integrated.
