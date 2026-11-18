"""Read-only SQL connectors for the two DATA-08 data products.

This module executes SQL after plan approval and policy validation.  The
connector applies a conservative SELECT-only check, database-side timeouts,
read-only credentials and a result-row limit.  It does not generate SQL or
replace the AST/allowlist/cost validator required by the PRD.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from time import perf_counter
from typing import Any

from sqlalchemy import URL, Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from src.config import Settings, get_settings

Domain = str
SUPPORTED_DOMAINS = ("car_sales", "ride_hailing")


class ConnectorError(RuntimeError):
    """Base error raised by a database connector."""


class UnsupportedDomainError(ConnectorError):
    """The requested data product has no configured connector."""


class ReadOnlyQueryError(ConnectorError):
    """The incoming statement is not one SELECT statement."""


class ResultLimitExceededError(ConnectorError):
    """The query returned more rows than the configured safe limit."""


@dataclass(frozen=True)
class QueryResult:
    domain: str
    columns: list[str]
    rows: list[dict[str, Any]]
    row_count: int
    elapsed_ms: float


def _select_statement(sql: str) -> str:
    """Return a normalized SELECT statement or reject it conservatively.

    Full AST policy validation belongs to the validator.  This small guard
    prevents accidental DDL/DML and multiple statements at the connector edge.
    Database reader roles still enforce read-only access independently.
    """

    statement = sql.strip()
    if statement.endswith(";"):
        statement = statement[:-1].rstrip()
    if not statement or ";" in statement or not re.match(r"(?is)^select\b", statement):
        raise ReadOnlyQueryError("Connector accepts exactly one SELECT statement")
    return statement


def _engine_for(domain: Domain, settings: Settings) -> Engine:
    timeout = settings.db_query_timeout_seconds
    if domain == "car_sales":
        url = URL.create(
            "mysql+pymysql",
            username=settings.car_db_reader_user,
            password=settings.car_db_reader_password,
            host=settings.car_db_host,
            port=settings.car_db_port,
            database=settings.car_db_name,
        )
        return create_engine(
            url,
            pool_pre_ping=True,
            connect_args={
                "connect_timeout": timeout,
                "read_timeout": timeout,
                "write_timeout": timeout,
            },
        )
    if domain == "ride_hailing":
        url = URL.create(
            "postgresql+psycopg2",
            username=settings.ride_db_reader_user,
            password=settings.ride_db_reader_password,
            host=settings.ride_db_host,
            port=settings.ride_db_port,
            database=settings.ride_db_name,
        )
        return create_engine(
            url,
            pool_pre_ping=True,
            connect_args={
                "connect_timeout": timeout,
                "options": (
                    f"-c statement_timeout={timeout * 1000} "
                    "-c default_transaction_read_only=on"
                ),
            },
        )
    raise UnsupportedDomainError(f"Unsupported domain: {domain}")


class ConnectorRegistry:
    """Own and reuse one connection pool per data product."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._engines: dict[str, Engine] = {}

    def engine(self, domain: Domain) -> Engine:
        if domain not in SUPPORTED_DOMAINS:
            raise UnsupportedDomainError(f"Unsupported domain: {domain}")
        if domain not in self._engines:
            self._engines[domain] = _engine_for(domain, self.settings)
        return self._engines[domain]

    def run_query(
        self,
        domain: Domain,
        sql: str,
        params: Mapping[str, Any] | None = None,
        max_rows: int | None = None,
    ) -> QueryResult:
        statement = _select_statement(sql)
        row_limit = max_rows or self.settings.db_max_rows
        if row_limit < 1 or row_limit > self.settings.db_max_rows:
            raise ValueError(f"max_rows must be between 1 and {self.settings.db_max_rows}")

        started = perf_counter()
        try:
            with self.engine(domain).connect() as connection:
                if domain == "car_sales":
                    connection.exec_driver_sql(
                        f"SET SESSION MAX_EXECUTION_TIME={self.settings.db_query_timeout_seconds * 1000}"
                    )
                result = connection.execute(text(statement), dict(params or {}))
                columns = list(result.keys())
                rows = [dict(row) for row in result.mappings().fetchmany(row_limit + 1)]
        except SQLAlchemyError as exc:
            raise ConnectorError(f"{domain} query failed: {exc}") from exc

        if len(rows) > row_limit:
            raise ResultLimitExceededError(f"{domain} returned more than {row_limit} rows")
        return QueryResult(
            domain=domain,
            columns=columns,
            rows=rows,
            row_count=len(rows),
            elapsed_ms=round((perf_counter() - started) * 1000, 3),
        )

    def close(self) -> None:
        for engine in self._engines.values():
            engine.dispose()
        self._engines.clear()

    def __enter__(self) -> ConnectorRegistry:
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()


def run_query(
    domain: Domain,
    sql: str,
    params: Mapping[str, Any] | None = None,
    max_rows: int | None = None,
) -> QueryResult:
    """Convenience entry point for callers that do not manage connection pools."""

    with ConnectorRegistry() as registry:
        return registry.run_query(domain, sql, params=params, max_rows=max_rows)
