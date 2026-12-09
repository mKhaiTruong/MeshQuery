"""Read-only SQL connectors for the two DATA-08 data products.

This module executes SQL after plan approval and policy validation.  The
connector applies a conservative SELECT-only check, database-side timeouts,
read-only credentials and a result-row limit.  It does not generate SQL or
replace the AST/allowlist/cost validator required by the PRD.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from time import perf_counter
from typing import Any, Literal

from sqlalchemy import URL, Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from src.agents.query_registry import Domain, data_coverage
from src.config import Settings, get_settings

SUPPORTED_DOMAINS = tuple(Domain)
# SQL đo tháng có dữ liệu của C (golden/sql/<domain>_data_coverage.sql), như scripts/report_data_coverage.py.
COVERAGE_SQL_DIR = Path(__file__).resolve().parents[2] / "golden" / "sql"
logger = logging.getLogger("ai20k.data_coverage")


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


CoverageOutcome = Literal["ok", "mismatch", "failed"]


def _reader_configured(domain: Domain, settings: Settings) -> bool:
    """Return whether the domain's read-only reader has credentials (empty password = no DB, e.g. tests)."""
    prefix = "marketing_db" if domain is Domain.MARKETING else "sales_db"
    return bool(getattr(settings, f"{prefix}_reader_password"))


def observed_month_bounds(rows: list[dict[str, Any]]) -> tuple[date, date] | None:
    """Return the first and last month with rows, each as its first day.

    Args:
        rows: Rows of a ``*_data_coverage.sql`` query, each with ``period`` as "YYYY-MM".

    Returns:
        ``(date(2026, 8, 1), date(2026, 11, 1))`` for periods 2026-08 … 2026-11; None when empty.
    """
    periods = sorted(str(row["period"]) for row in rows)
    if not periods:
        return None
    return date.fromisoformat(f"{periods[0]}-01"), date.fromisoformat(f"{periods[-1]}-01")


def _months(bounds: tuple[date, date] | None) -> str:
    return "none" if bounds is None else f"{bounds[0]:%Y-%m}..{bounds[1]:%Y-%m}"


async def check_data_coverage(
    settings: Settings | None = None,
    *,
    run_query: Callable[[Domain, str], QueryResult] | None = None,
    timeout: float | None = None,
) -> dict[Domain, CoverageOutcome]:
    """Compare each domain's observed data months with the coverage declared in the catalog.

    Runs the read-only coverage SQL per domain in a worker thread, bounded by ``timeout``
    (default: ``db_query_timeout_seconds``). Never raises: a mismatch logs
    ``data_coverage_mismatch``, a DB error or timeout logs ``data_coverage_check_failed``,
    a match logs ``data_coverage_ok``. A domain whose reader has no password is skipped
    silently (no DB configured, e.g. tests or local mock).

    Args:
        settings: App settings; defaults to ``get_settings()``.
        run_query: Read-only query runner ``(domain, sql) -> QueryResult``; defaults to a
            ``ConnectorRegistry`` closed after the check. Injected by tests.
        timeout: Seconds per domain before the check counts as failed.

    Returns:
        Outcome per checked domain, e.g. ``{Domain.MARKETING: "ok", Domain.SALES: "mismatch"}``;
        skipped domains are absent.
    """
    settings = settings or get_settings()
    domains = [domain for domain in Domain if _reader_configured(domain, settings)]
    if not domains:
        return {}
    limit = timeout if timeout is not None else settings.db_query_timeout_seconds
    registry = None
    if run_query is None:
        registry = ConnectorRegistry(settings)
        run_query = registry.run_query
    outcomes: dict[Domain, CoverageOutcome] = {}
    try:
        for domain in domains:
            try:
                declared = data_coverage()[domain]
                sql = (COVERAGE_SQL_DIR / f"{domain.value}_data_coverage.sql").read_text(encoding="utf-8")
                result = await asyncio.wait_for(asyncio.to_thread(run_query, domain, sql), limit)
                observed = observed_month_bounds(result.rows)
            except Exception as exc:  # noqa: BLE001 — kiểm lúc khởi động không được làm sập app
                logger.warning("data_coverage_check_failed domain=%s error=%s", domain.value, type(exc).__name__)
                outcomes[domain] = "failed"
                continue
            expected = (declared.first_month, declared.last_month)
            if observed != expected:
                logger.warning(
                    "data_coverage_mismatch domain=%s declared=%s observed=%s",
                    domain.value, _months(expected), _months(observed),
                )
                outcomes[domain] = "mismatch"
            else:
                logger.info("data_coverage_ok domain=%s months=%s", domain.value, _months(observed))
                outcomes[domain] = "ok"
    finally:
        if registry is not None:
            await asyncio.to_thread(registry.close)
    return outcomes
