# Two demo databases

The car sales product runs in MySQL (`cars.car_sales`), and the ride hailing
product runs in PostgreSQL (`rides.ride_trips`). Both contain synthetic seed
data for September and October 2026 in HN and HCM. The semantic definitions
are in `catalog/data_products.yaml`.

These are demo assumptions awaiting team B's review: both domains use VND,
business timestamps are in Asia/Ho_Chi_Minh, and only `COMPLETED` rows count.
Cancelled rows are excluded. Tax and refunds on completed records are not
modeled in this small seed. The seed is illustrative, not real business data.

## Start

Docker Desktop must be running. `.env.db` is a local, ignored file containing
demo database credentials. On a new clone, copy `.env.db.example` to `.env.db`
and replace the passwords before starting the services.

From the repository root in PowerShell:

```powershell
docker compose up -d mysql postgres
docker compose ps
```

The SQL files under `db/mysql/init` and `db/postgres/init` run automatically
only when their respective Docker volumes are empty. The database contents
live in Docker named volumes, outside Git. Do not run `docker compose down -v`
unless you intentionally want to remove those volumes and reseed.

## Inspect the data

```powershell
docker compose exec mysql mysql -u cars_loader -p cars
```

At the password prompt, use `MYSQL_PASSWORD` from your local `.env.db`. Then:

```sql
SHOW TABLES;
SELECT COUNT(*) AS rows_total FROM car_sales;
SELECT * FROM car_sales ORDER BY sale_id LIMIT 5;
```

Use `exit` to leave MySQL.

```powershell
docker compose exec postgres psql -U rides_loader -d rides
```

Then:

```sql
\dt
SELECT COUNT(*) AS rows_total FROM ride_trips;
SELECT * FROM ride_trips ORDER BY trip_id LIMIT 5;
```

Use `\q` to leave PostgreSQL. Both tables should have 8 rows. The MySQL
service is also available to desktop clients at `localhost:3307`, and
PostgreSQL at `localhost:5433`.

## Seed cross-check

Only `COMPLETED` rows count. The expected monthly totals are:

| Month | Region | Valid car sales | Car revenue (VND) | Completed rides | Ride revenue (VND) |
| --- | --- | ---: | ---: | ---: | ---: |
| 2026-09 | HCM | 1 | 700,000,000 | 1 | 120,000 |
| 2026-09 | HN | 2 | 1,100,000,000 | 2 | 250,000 |
| 2026-10 | HCM | 2 | 1,400,000,000 | 1 | 140,000 |
| 2026-10 | HN | 1 | 550,000,000 | 2 | 300,000 |

These are separate per-domain aggregates. The later aggregator should join
them on `(month, region_code)` and report missing pairs explicitly.

The loader accounts are only for initialization and manual inspection. The
application connector uses the separate read-only accounts described below.

## Read-only connector accounts

The init scripts create `cars_reader` and `rides_reader` from credentials in
the ignored `.env.db`. These accounts have `SELECT` access only. For an existing
Docker volume, recreate the containers and apply the scripts once; do not remove
the volumes unless you intend to reseed all data.

Connector settings are read from `.env` and `.env.db`. Local Python uses ports
3307/5433; the Compose backend overrides the hosts and ports to `mysql:3306` and
`postgres:5432`.

Run all three golden cases (six source queries) from the repository root:

```powershell
.\.venv\Scripts\python.exe scripts\run_golden_sql.py
```

The command must report Q1, Q2 and Q3 as `PASS`. Add `--json` to print the full
per-source results, joined results, Q3 changes and query timings.
