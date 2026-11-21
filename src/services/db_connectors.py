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

from src.agents.query_registry import Domain
from src.config import Settings, get_settings

SUPPORTED_DOMAINS = tuple(Domain)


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
    domain: Domain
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
    prefix = "marketing_db" if domain is Domain.MARKETING else "sales_db"
    url = URL.create(
        "postgresql+psycopg2",
        username=getattr(settings, f"{prefix}_reader_user"),
        password=getattr(settings, f"{prefix}_reader_password"),
        host=getattr(settings, f"{prefix}_host"),
        port=getattr(settings, f"{prefix}_port"),
        database=getattr(settings, f"{prefix}_name"),
    )
    return create_engine(
        url,
        pool_pre_ping=True,
        connect_args={
            "connect_timeout": timeout,
            "options": f"-c statement_timeout={timeout * 1000} -c default_transaction_read_only=on",
        },
    )


class ConnectorRegistry:
    """Own and reuse one connection pool per data product."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._engines: dict[Domain, Engine] = {}

    def engine(self, domain: Domain | str) -> Engine:
        try:
            selected_domain = Domain(domain)
        except ValueError as exc:
            raise UnsupportedDomainError(f"Unsupported domain: {domain}") from exc
        if selected_domain not in self._engines:
            self._engines[selected_domain] = _engine_for(selected_domain, self.settings)
        return self._engines[selected_domain]

    def run_query(
        self,
        domain: Domain | str,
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
                result = connection.execute(text(statement), dict(params or {}))
                columns = list(result.keys())
                rows = [dict(row) for row in result.mappings().fetchmany(row_limit + 1)]
        except SQLAlchemyError as exc:
            raise ConnectorError(f"{domain} query failed: {exc}") from exc

        if len(rows) > row_limit:
            raise ResultLimitExceededError(f"{domain} returned more than {row_limit} rows")
        return QueryResult(
            domain=Domain(domain),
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
    domain: Domain | str,
    sql: str,
    params: Mapping[str, Any] | None = None,
    max_rows: int | None = None,
) -> QueryResult:
    """Convenience entry point for callers that do not manage connection pools."""

    with ConnectorRegistry() as registry:
        return registry.run_query(domain, sql, params=params, max_rows=max_rows)
