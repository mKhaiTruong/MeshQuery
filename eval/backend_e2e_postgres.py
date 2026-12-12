"""Run the E2E fixture on a disposable, loopback-only PostgreSQL container."""

import os
import secrets
import subprocess
from contextlib import contextmanager
from time import perf_counter, sleep

from eval.backend_e2e_fixture import SCHEMA, fixture_rows
from src.config import get_settings
from src.services.db_connectors import ConnectorRegistry

TABLES = {"marketing": ("campaigns", "ad_spend"), "sales": ("orders", "refunds", "order_attribution")}


def docker(*args, **kwargs):
    return subprocess.run(["docker", *args], text=True, encoding="utf-8", capture_output=True, check=True,
                          timeout=60, **kwargs).stdout.strip()


def literal(value):
    return "'" + value.replace("'", "''") + "'" if isinstance(value, str) else str(value)


class RecordedPostgres:
    def __init__(self, settings):
        self.registry = ConnectorRegistry(settings)
        self.executions = []

    def close(self):
        self.registry.close()

    def run_query(self, domain, sql, *, params=None):
        started = perf_counter()
        status = "source_error"
        try:
            result = self.registry.run_query(domain, sql, params=params)
            status = "ok"
            return result
        finally:
            self.executions.append(dict(domain=domain, status=status, elapsed_ms=(perf_counter() - started) * 1000))


@contextmanager
def postgres_fixture():
    name = "data08-e2e-" + secrets.token_hex(6)
    owner_password, reader_password = secrets.token_hex(20), secrets.token_hex(20)
    env = {**os.environ, "POSTGRES_PASSWORD": owner_password}
    docker("run", "--rm", "--detach", "--pull=never", "--name", name, "--publish", "127.0.0.1::5432",
           "--env", "POSTGRES_PASSWORD", "postgres:16-alpine", env=env)
    try:
        for _ in range(30):
            try:
                docker("exec", name, "pg_isready", "-h", "127.0.0.1", "-U", "postgres")
                break
            except subprocess.CalledProcessError:
                sleep(1)
        else:
            raise RuntimeError("PostgreSQL test fixture failed to start")
        port = int(docker("port", name, "5432/tcp").rsplit(":", 1)[1])

        def psql(database, sql):
            return docker("exec", "-i", name, "psql", "-q", "-v", "ON_ERROR_STOP=1",
                          "-U", "postgres", "-d", database, input=sql)

        psql("postgres", f"CREATE ROLE fixture_reader LOGIN PASSWORD '{reader_password}';\n"
             "CREATE DATABASE marketing;\nCREATE DATABASE sales;\n")
        fixture = fixture_rows()
        settings = {}
        for domain, tables in TABLES.items():
            statements = []
            for table in tables:
                ddl = SCHEMA[table]
                for name_date in ("spend_date", "order_date", "refunded_at"):
                    ddl = ddl.replace(name_date + " TEXT", name_date + " DATE")
                ddl = ddl.replace("credit_weight REAL", "credit_weight NUMERIC")
                statements.append(f"CREATE TABLE {table} ({ddl});")
                rows = [", ".join(map(literal, row)) for row in fixture[table]]
                statements.append(f"INSERT INTO {table} VALUES (" + "), (".join(rows) + ");")
                statements.append(f"GRANT SELECT ON {table} TO fixture_reader;")
            psql(domain, "\n".join(statements))
            settings.update({
                f"{domain}_db_host": "127.0.0.1", f"{domain}_db_port": port, f"{domain}_db_name": domain,
                f"{domain}_db_reader_user": "fixture_reader", f"{domain}_db_reader_password": reader_password,
            })
        config = get_settings().model_copy(update=settings)
        yield lambda: RecordedPostgres(config)
    finally:
        docker("stop", "--time", "3", name)
