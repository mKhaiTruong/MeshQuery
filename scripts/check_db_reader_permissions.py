"""Issue #116: inspect local PostgreSQL reader ACLs independently of the SQL guard."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import psycopg2
from psycopg2 import sql
from psycopg2.extras import RealDictCursor

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.config import Settings  # noqa: E402

EXPECTED_TABLES = {"marketing": {"campaigns", "ad_spend"}, "sales": {"orders", "refunds", "order_attribution"}}
WRITE_PRIVILEGES = ("insert", "update", "delete", "truncate", "references", "trigger")
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
ROLE_SQL = """
SELECT rolname, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls,
       has_database_privilege(oid, current_database(), 'CREATE') AS database_create,
       has_schema_privilege(oid, 'public', 'CREATE') AS schema_create
FROM pg_roles WHERE rolname = current_user OR pg_has_role(current_user, oid, 'MEMBER')
ORDER BY rolname
"""
TABLE_SQL = """
SELECT c.relname AS table_name,
       pg_get_userbyid(c.relowner) AS owner,
       pg_has_role(current_user, c.relowner, 'MEMBER') AS can_assume_owner,
       has_table_privilege(c.oid, 'SELECT') AS select,
       has_table_privilege(c.oid, 'INSERT') AS insert,
       has_table_privilege(c.oid, 'UPDATE') AS update,
       has_table_privilege(c.oid, 'DELETE') AS delete,
       has_table_privilege(c.oid, 'TRUNCATE') AS truncate,
       has_table_privilege(c.oid, 'REFERENCES') AS references,
       has_table_privilege(c.oid, 'TRIGGER') AS trigger,
       ARRAY(SELECT r.rolname FROM pg_roles r WHERE r.rolname<>current_user
             AND pg_has_role(current_user, r.oid, 'MEMBER')
             AND (has_table_privilege(r.oid, c.oid, 'INSERT')
                  OR has_table_privilege(r.oid, c.oid, 'UPDATE')
                  OR has_table_privilege(r.oid, c.oid, 'DELETE')
                  OR has_table_privilege(r.oid, c.oid, 'TRUNCATE')
                  OR has_table_privilege(r.oid, c.oid, 'REFERENCES')
                  OR has_table_privilege(r.oid, c.oid, 'TRIGGER'))) AS assumable_write_roles,
       (SELECT a.attname FROM pg_attribute a WHERE a.attrelid=c.oid
        AND a.attnum > 0 AND NOT a.attisdropped ORDER BY a.attnum LIMIT 1) AS first_column
FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace
WHERE n.nspname='public' AND c.relkind IN ('r','p') ORDER BY c.relname
"""
IDENTITY_SQL = """
SELECT current_user AS current_user, session_user AS session_user,
       current_database() AS database, current_setting('server_version') AS server_version,
       current_setting('transaction_read_only') AS transaction_read_only,
       has_database_privilege(current_database(), 'CREATE') AS database_create,
       has_database_privilege(current_database(), 'TEMP') AS database_temp,
       has_schema_privilege('public', 'CREATE') AS schema_create,
       has_schema_privilege('public', 'USAGE') AS schema_usage,
       (SELECT pg_has_role(current_user, datdba, 'MEMBER') FROM pg_database
        WHERE datname=current_database()) AS can_assume_database_owner,
       (SELECT pg_has_role(current_user, nspowner, 'MEMBER') FROM pg_namespace
        WHERE nspname='public') AS can_assume_schema_owner
"""


def connection_parameters(settings, domain):
    """Allow loopback endpoints only. Never serialize the returned credential mapping."""
    if domain not in EXPECTED_TABLES:
        raise ValueError("Unknown domain")
    prefix = f"{domain}_db"
    host = getattr(settings, f"{prefix}_host")
    if host not in LOCAL_HOSTS:
        raise ValueError("Only loopback local/dev DB endpoints are supported")
    return {
        "host": host,
        "port": getattr(settings, f"{prefix}_port"),
        "dbname": getattr(settings, f"{prefix}_name"),
        "user": getattr(settings, f"{prefix}_reader_user"),
        "password": getattr(settings, f"{prefix}_reader_password"),
        "connect_timeout": 5,
        # This session tests ACL enforcement, not the connector's transaction setting.
        "options": "-c default_transaction_read_only=off -c statement_timeout=5000 -c lock_timeout=1000",
    }


def policy_findings(identity, roles, tables, domain):
    findings = []
    for flag in ("database_create", "schema_create", "can_assume_database_owner", "can_assume_schema_owner"):
        if identity[flag]:
            findings.append({"code": flag})
    for role in roles:
        for flag in (
            "rolsuper",
            "rolcreatedb",
            "rolcreaterole",
            "rolreplication",
            "rolbypassrls",
            "database_create",
            "schema_create",
        ):
            if role[flag]:
                findings.append({"code": flag, "role": role["rolname"]})
    missing = EXPECTED_TABLES[domain] - {table["table_name"] for table in tables}
    for name in sorted(missing):
        findings.append({"code": "expected_table_missing", "table": name})
    for table in tables:
        if not table["select"]:
            findings.append({"code": "select_missing", "table": table["table_name"]})
        for privilege in WRITE_PRIVILEGES:
            if table[privilege]:
                findings.append({"code": "write_privilege", "table": table["table_name"], "privilege": privilege})
        if table["can_assume_owner"]:
            findings.append({"code": "can_assume_table_owner", "table": table["table_name"]})
        if table["assumable_write_roles"]:
            findings.append(
                {"code": "assumable_write_role", "table": table["table_name"], "roles": table["assumable_write_roles"]}
            )
    return findings


def write_probe(cursor, table, operation):
    """Zero-row DML inside a savepoint; no DROP/TRUNCATE and no data-changing rows."""
    target = sql.Identifier("public", table["table_name"])
    column = sql.Identifier(table["first_column"])
    statements = {
        "INSERT": sql.SQL("INSERT INTO {} SELECT * FROM {} WHERE FALSE").format(target, target),
        "UPDATE": sql.SQL("UPDATE {} SET {}={} WHERE FALSE").format(target, column, column),
        "DELETE": sql.SQL("DELETE FROM {} WHERE FALSE").format(target),
    }
    cursor.execute("SAVEPOINT permission_probe")
    try:
        cursor.execute(statements[operation])
        result = {"operation": operation, "status": "ALLOWED", "sqlstate": None, "affected_rows": cursor.rowcount}
    except psycopg2.Error as exc:
        result = {
            "operation": operation,
            "status": "DENIED" if exc.pgcode == "42501" else "INCONCLUSIVE",
            "sqlstate": exc.pgcode,
        }
    finally:
        cursor.execute("ROLLBACK TO SAVEPOINT permission_probe")
        cursor.execute("RELEASE SAVEPOINT permission_probe")
    return result


def audit_domain(settings, domain, *, probe_writes=False, connect=psycopg2.connect):
    params = connection_parameters(settings, domain)
    result = {
        "domain": domain,
        "endpoint": f"{params['host']}:{params['port']}",
        "configured_user": params["user"],
        "scope": "public base/partitioned tables; local/dev only",
        "status": "ERROR",
    }
    connection = None
    try:
        connection = connect(**params)
        with connection.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(IDENTITY_SQL)
            identity = dict(cursor.fetchone())
            cursor.execute(ROLE_SQL)
            roles = [dict(row) for row in cursor.fetchall()]
            cursor.execute(TABLE_SQL)
            tables = [dict(row) for row in cursor.fetchall()]
            findings = policy_findings(identity, roles, tables, domain)
            if identity["current_user"] != params["user"] or identity["database"] != params["dbname"]:
                findings.append({"code": "identity_mismatch"})
            result.update(identity=identity, reachable_roles=roles, tables=tables, findings=findings)
            for table in tables:
                if table["select"]:
                    cursor.execute(
                        sql.SQL("SELECT * FROM {} LIMIT 0").format(sql.Identifier("public", table["table_name"]))
                    )
                    table["select_probe"] = "PASS"
                else:
                    table["select_probe"] = "SKIPPED_MISSING_SELECT"
                table["write_probes"] = []
                # An already overprivileged role is a finding; do not exercise its writes.
                if probe_writes and not findings and identity["transaction_read_only"] == "off":
                    table["write_probes"] = [write_probe(cursor, table, op) for op in ("INSERT", "UPDATE", "DELETE")]
            probes = [probe for table in tables for probe in table["write_probes"]]
            if any(probe["status"] == "ALLOWED" for probe in probes):
                findings.append({"code": "unexpected_write_allowed"})
            incomplete = probe_writes and (
                len(probes) != len(tables) * 3 or any(probe["status"] == "INCONCLUSIVE" for probe in probes)
            )
            result.update(
                identity=identity,
                reachable_roles=roles,
                tables=tables,
                findings=findings,
                status="FINDINGS" if findings else "INCONCLUSIVE" if incomplete else "PASS",
                write_probe_requested=probe_writes,
                drop_check="Ownership/schema ownership/role escalation inspected; DROP was not executed.",
                rollback="always; connection closed without commit",
            )
    except psycopg2.Error as exc:
        result["error"] = {"type": type(exc).__name__, "sqlstate": exc.pgcode}
    finally:
        if connection is not None:
            try:
                connection.rollback()
            except psycopg2.Error as exc:
                result.update(status="ERROR", cleanup_error={"type": type(exc).__name__, "sqlstate": exc.pgcode})
            finally:
                connection.close()
    return result


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "--probe-writes",
        action="store_true",
        help="Exercise zero-row INSERT/UPDATE/DELETE on loopback DBs, always rollback",
    )
    cli.add_argument("--output", type=Path, help="Write sanitized JSON to a new file; default stdout")
    args = cli.parse_args(argv)
    if args.output and (args.output.exists() or not args.output.parent.is_dir()):
        cli.error("Output must be a new file in an existing directory")
    try:
        settings = Settings()
        # Validate BOTH endpoints before making any DB connection.
        for domain in EXPECTED_TABLES:
            connection_parameters(settings, domain)
    except Exception as exc:
        cli.error(f"Local configuration invalid ({type(exc).__name__}); credential values omitted")
    results = [audit_domain(settings, domain, probe_writes=args.probe_writes) for domain in EXPECTED_TABLES]
    artifact = {
        "schema_version": "1.0.0",
        "issue": 116,
        "run": {
            "started_at": datetime.now(UTC).isoformat(),
            "commit_sha": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "scope": "local/dev only; no live permission changes",
        },
        "results": results,
        "status": "PASS" if all(item["status"] == "PASS" for item in results) else "ATTENTION",
    }
    serialized = json.dumps(artifact, ensure_ascii=True, indent=2) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(serialized)
    else:
        print(serialized, end="")
    return int(artifact["status"] != "PASS")


if __name__ == "__main__":
    raise SystemExit(main())
