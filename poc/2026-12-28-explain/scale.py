"""Time the approved SQL on 100k / 1M / 3M orders and compare with what EXPLAIN says beforehand ($0, spare Postgres on port 5449).

    .venv/Scripts/python.exe poc/2026-12-28-explain/scale.py --sizes 100000 1000000 3000000 --repeats 3 --output poc/2026-12-28-explain/results.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import date
from pathlib import Path
from statistics import median

import psycopg2

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
sys.stdout.reconfigure(encoding="utf-8")

import local_stack as ls  # noqa: E402

HOME = Path("C:/Users/S16/mesh-own/pg")
ls.HOME, ls.CLUSTER, ls.SECRETS = HOME, HOME / "cluster", HOME / "secrets.json"
SQL = {"marketing": "mkt_spend_by_campaign.sql", "sales": "sales_net_sales_by_campaign_linear.sql"}
FILL = {
    "marketing": """
        INSERT INTO campaigns SELECT 'c' || i, 'Campaign ' || i, (ARRAY['facebook','google','tiktok','email'])[1 + i % 4] FROM generate_series(1, 200) i;
        INSERT INTO ad_spend SELECT 's' || i, DATE '2026-08-01' + (i % 122), 'c' || (1 + i % 200), 1000 * (i % 900), 1000 * (i % 4000) FROM generate_series(1, {n} / 10) i;
    """,
    "sales": """
        INSERT INTO orders SELECT 'o' || i, DATE '2026-08-01' + (i % 122), CASE WHEN i % 12 = 0 THEN 'cancelled' ELSE 'completed' END, 100000 + i % 900000, i % 50000 FROM generate_series(1, {n}) i;
        INSERT INTO refunds SELECT 'r' || i, 'o' || (i * 8), DATE '2026-08-01' + ((i * 8) % 122) + i % 45, 20000 FROM generate_series(1, {n} / 8) i;
        INSERT INTO order_attribution SELECT 'o' || i, 'c' || (1 + i % 200), CASE WHEN i % 5 = 0 THEN 0.5 ELSE 1 END FROM generate_series(1, {n}) i;
        INSERT INTO order_attribution SELECT 'o' || i, 'c' || (1 + (i + 7) % 200), 0.5 FROM generate_series(5, {n}, 5) i;
    """,
}
WINDOWS = {"1 tháng": (date(2026, 10, 1), date(2026, 11, 1)), "4 tháng": (date(2026, 8, 1), date(2026, 12, 1))}


def scans(node: dict, key) -> float:
    """Add up ``key(node)`` over every node that reads a table."""
    return (key(node) if "Relation Name" in node else 0) + sum(scans(child, key) for child in node.get("Plans", []))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--sizes", type=int, nargs="+", default=[100_000, 1_000_000, 3_000_000])
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args()
    if ls.port_open(5449):
        raise SystemExit("cổng 5449 đang bận: tắt app riêng trước")
    pg = ls.Postgres(Path("D:/tools/postgres16/pgsql/bin"), 5449)
    pg.start()
    os.environ.update(pg.backend_env())
    secret = json.loads(ls.SECRETS.read_text(encoding="utf-8"))["superuser"]
    base = {"host": "127.0.0.1", "port": 5449, "user": "postgres", "password": secret}
    from src.config import get_settings
    from src.services.db_connectors import ConnectorRegistry

    admin, out = psycopg2.connect(dbname="postgres", **base), []
    admin.autocommit = True
    try:
        for size in args.sizes:
            started = time.perf_counter()
            for domain in SQL:
                admin.cursor().execute(f"DROP DATABASE IF EXISTS scale_{domain}")
                admin.cursor().execute(f"CREATE DATABASE scale_{domain}")
                new = psycopg2.connect(dbname=f"scale_{domain}", **base)
                new.autocommit = True
                cur = new.cursor()
                cur.execute((ROOT / "db" / domain / "init" / "00_schema.sql").read_text(encoding="utf-8"))
                cur.execute(FILL[domain].format(n=size))
                cur.execute("ANALYZE")
                reader = getattr(get_settings(), f"{domain}_db_reader_user")
                cur.execute(f'GRANT USAGE ON SCHEMA public TO "{reader}"; GRANT SELECT ON ALL TABLES IN SCHEMA public TO "{reader}"')
                new.close()
            print(f"── {size:,} đơn (nạp {time.perf_counter() - started:.0f}s)")
            settings = get_settings().model_copy(update={"marketing_db_name": "scale_marketing", "sales_db_name": "scale_sales", "db_query_timeout_seconds": 60})
            with ConnectorRegistry(settings) as registry:
                from sqlalchemy import text
                for domain, name in SQL.items():
                    sql = (ROOT / "golden" / "sql" / name).read_text(encoding="utf-8")
                    for label, (start, end) in WINDOWS.items():
                        params = {"grain": "month", "period_start": start, "period_end": end}
                        params |= {"channels": None, "exclude_channels": None} if domain == "marketing" else {"as_of_date": date(2026, 12, 5)}
                        times, asks = [], []
                        for _ in range(args.repeats):
                            began = time.perf_counter()
                            registry.run_query(domain, sql, params)
                            times.append(time.perf_counter() - began)
                        with registry.engine(domain).connect() as con:
                            for _ in range(20):
                                began = time.perf_counter()
                                guess = con.execute(text("EXPLAIN (FORMAT JSON) " + sql), params).scalar_one()[0]["Plan"]
                                asks.append((time.perf_counter() - began) * 1000)
                            real = con.execute(text("EXPLAIN (ANALYZE, FORMAT JSON, TIMING OFF) " + sql), params).scalar_one()[0]["Plan"]
                        row = {
                            "orders": size, "domain": domain, "window": label, "seconds": round(median(times), 3), "explain_ms_p95": round(sorted(asks)[18], 2),
                            "guess_rows": int(scans(guess, lambda node: node["Plan Rows"])), "cost": round(guess["Total Cost"]),
                            "read_rows": int(scans(real, lambda node: (node["Actual Rows"] + node.get("Rows Removed by Filter", 0)) * node["Actual Loops"])),
                        }
                        out.append(row)
                        print("  ", row)
    finally:
        for domain in SQL:
            admin.cursor().execute(f"DROP DATABASE IF EXISTS scale_{domain}")
        admin.close()
        pg.stop()
    if args.output:
        args.output.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
