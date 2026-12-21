"""Compute the expected result of every golden SQL in labels_v1.yaml from the seed data ($0, offline).

Loads db/marketing/init + db/sales/init (schema + seed) into one in-memory DuckDB under schemas
``marketing`` / ``sales``, translates each Postgres SQL with sqlglot, runs it and writes the rows.
Any SQL that fails to translate or run stops the build (fail loud).

    python eval/human_ladder/build_expected.py \
        --labels eval/human_ladder/labels_v1.yaml \
        --output eval/human_ladder/expected_v1.json \
        --run-name expected_v1 --note "golden SQL draft, labels not reviewed yet"
"""

from __future__ import annotations

import argparse
import datetime as dt
import decimal
import json
import subprocess
import sys
from pathlib import Path

import duckdb
import sqlglot
import yaml

ROOT = Path(__file__).resolve().parents[2]


def _load_domain(con: duckdb.DuckDBPyConnection, domain: str) -> None:
    con.execute(f"CREATE SCHEMA {domain}")
    con.execute(f"SET schema = '{domain}'")
    for path in sorted((ROOT / "db" / domain / "init").glob("*.sql")):
        for statement in sqlglot.transpile(path.read_text(encoding="utf-8"), read="postgres", write="duckdb"):
            if statement.strip().upper().split(" ")[0] in {"BEGIN", "COMMIT"}:  # seed bọc transaction riêng
                continue
            con.execute(statement)
    con.execute("SET schema = 'main'")


def _jsonable(value):
    if isinstance(value, decimal.Decimal):
        return float(value)
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--labels", type=Path, default=ROOT / "eval/human_ladder/labels_v1.yaml")
    parser.add_argument("--output", type=Path, default=ROOT / "eval/human_ladder/expected_v1.json")
    parser.add_argument("--run-name", default="expected_v1")
    parser.add_argument("--note", default="")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # console Windows cp1252 không in được tiếng Việt

    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    meta = {"run_name": args.run_name, "note": args.note, "commit": commit, "date": dt.date.today().isoformat(),
            "duckdb": duckdb.__version__, "sqlglot": sqlglot.__version__, "labels": args.labels.relative_to(ROOT).as_posix()}
    print("== build_expected", json.dumps(meta, ensure_ascii=False))

    con = duckdb.connect()
    for domain in ("marketing", "sales"):
        _load_domain(con, domain)

    labels = yaml.safe_load(args.labels.read_text(encoding="utf-8"))
    results = {}
    for intent in labels["intents"]:
        if not intent.get("sql"):
            continue
        duck_sql = sqlglot.transpile(intent["sql"], read="postgres", write="duckdb")[0]
        cursor = con.execute(duck_sql)
        columns = [d[0] for d in cursor.description]
        rows = [[_jsonable(v) for v in row] for row in cursor.fetchall()]
        results[intent["id"]] = {"columns": columns, "rows": rows}
        print(f"{intent['id']}  {len(rows)} row(s)  {columns}  {rows[:2]}")

    args.output.write_text(json.dumps({"meta": meta, "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {args.output.as_posix()}  ({len(results)} SQL)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
