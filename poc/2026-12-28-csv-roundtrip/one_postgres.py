"""Seed → 2 CSV → a new real Postgres database → the app's own connector, SQL and report ($0). Uses the spare cluster on port 5449."""
import os, random, sys
from pathlib import Path
here = Path(__file__).resolve().parent; root = here.parents[1]
sys.path[:0] = [str(here), str(root), str(root / "scripts")]; sys.stdout.reconfigure(encoding="utf-8")
import local_stack as ls
home = Path("C:/Users/S16/mesh-own/pg"); ls.HOME, ls.CLUSTER, ls.SECRETS = home, home / "cluster", home / "secrets.json"
if ls.port_open(5449):
    raise SystemExit("postgres: bỏ qua, app riêng đang mở")
sys.path.insert(0, str(root / "eval" / "numbers"))
import audit, check, export
from src.shop import reader as loader
import psycopg2
pg = ls.Postgres(Path("C:/tools/postgres16/pgsql/bin"), 5449); pg.start()
names = {"marketing": "csv_marketing", "sales": "csv_sales"}
try:
    os.environ.update(pg.backend_env())
    import json
    secrets = json.loads(ls.SECRETS.read_text(encoding="utf-8"))
    admin = next(value for key, value in secrets.items() if "postgres" in key.lower() or "admin" in key.lower() or "super" in key.lower())
    data = check.original(0, 5, False); style = export.STYLES["số Việt, dd/mm, dấu ;"]; rng = random.Random(5)
    loaded, asked = check.load_like_the_owner(export.ads_files(data, style, rng)[0], export.orders_file(data, style, rng), {"date_order": "dmy", "campaign.kind": "id"})
    base = {"host": "127.0.0.1", "port": 5449, "user": "postgres", "password": admin}
    con = psycopg2.connect(dbname="postgres", **base); con.autocommit = True
    from src.config import get_settings
    settings = get_settings()
    for domain, name in names.items():
        con.cursor().execute(f"DROP DATABASE IF EXISTS {name}"); con.cursor().execute(f"CREATE DATABASE {name}")
        new = psycopg2.connect(dbname=name, **base)
        with new:
            cur = new.cursor(); cur.execute((root / "db" / domain / "init" / "00_schema.sql").read_text(encoding="utf-8"))
            for table, rows in loaded.tables().items():
                if table.startswith(domain) and rows:
                    cur.executemany(f"INSERT INTO {table.split('.')[1]} VALUES ({', '.join(['%s'] * len(rows[0]))})", rows)
            reader = getattr(settings, f"{domain}_db_reader_user")
            cur.execute(f'GRANT USAGE ON SCHEMA public TO "{reader}"; GRANT SELECT ON ALL TABLES IN SCHEMA public TO "{reader}"')
        new.close()
    from src.services.db_connectors import ConnectorRegistry
    settings = settings.model_copy(update={"marketing_db_name": names["marketing"], "sales_db_name": names["sales"]})
    good = cells = 0
    with ConnectorRegistry(settings) as registry:
        for start, end in check.MONTHS:
            truth = audit.Truth(data, start, end); flags = truth.flagged()
            q = {"metric": "roas_gap", "grain": "month", "filters": {}, "marks": [start, end], "intent": "UC03", "scope": None, "span": (0, 1)}
            built = audit.build_query_plan(audit._analysis(q, {}), validator=audit.AnyQuery(), max_rows_scanned=10**9)
            rows = {r.campaign_id: (r.ad_spend, r.attributed_revenue, r.reconciled_revenue, r.flagged) for r in audit.ReconciliationEngine().reconcile(built.plan, audit.execute_plan(built.plan, built.bindings, registry)).rows}
            want = {c: (float(v), float(truth.claimed[c]), float(truth.earned.get(c, 0)), flags[c]) for c, v in truth.spend.items()}
            cells += len(want); good += sum(rows.get(c) == v for c, v in want.items()) if set(rows) == set(want) else 0
    print(f"postgres thật: {good}/{cells} ô khớp (đã hỏi: {asked})")
    for name in names.values():
        con.cursor().execute(f"DROP DATABASE {name}")
    con.close()
finally:
    pg.stop()
