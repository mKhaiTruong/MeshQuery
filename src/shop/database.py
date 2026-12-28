"""One DuckDB per shop with the app's own tables, answering the app's approved Postgres SQL.

A shop never shares a database with another shop or with the sample data, so no query can mix two of them, and deleting a
shop is deleting its files.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from time import perf_counter
from typing import Any

import duckdb
import sqlglot

from src.agents.query_registry import DataScope, Domain
from src.services.db_connectors import ConnectorError, QueryResult, _select_statement

SCHEMAS = Path(__file__).resolve().parents[2] / "db"
ROWS_AT_ONCE = 50_000


@cache
def _schema() -> tuple[str, ...]:
    """Return the app's CREATE statements for DuckDB; translating them takes longer than running them."""
    statements = []
    for domain in Domain:
        statements += [f"CREATE SCHEMA {domain.value}", f"SET schema = '{domain.value}'"]
        for path in sorted((SCHEMAS / domain.value / "init").glob("*schema*.sql")):
            statements += sqlglot.transpile(path.read_text(encoding="utf-8"), read="postgres", write="duckdb")
    return tuple(statements)


@cache
def _translated(sql: str) -> str:
    return sqlglot.transpile(_select_statement(sql), read="postgres", write="duckdb")[0]


class ShopDatabase:
    """The tables of one shop. Has the ``run_query`` of the app's Postgres connector, so ``execute_plan`` takes it as it is."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    @classmethod
    def create(cls, tables: Mapping[str, list[tuple]], path: Path | None = None) -> ShopDatabase:
        """Make a new database at ``path`` (None: in memory) and put the rows in."""
        con = duckdb.connect(str(path) if path else ":memory:", config={"threads": 1})
        for statement in _schema():
            con.execute(statement)
        for table, rows in tables.items():
            for start in range(0, len(rows), ROWS_AT_ONCE):  # whole columns at a time: one row at a time takes minutes for a real shop
                columns = [list(column) for column in zip(*rows[start : start + ROWS_AT_ONCE], strict=True)]
                con.execute(f"INSERT INTO {table} SELECT {', '.join('unnest(?)' for _ in columns)}", columns)
        return cls(con)

    def run_query(self, domain: Domain, sql: str, params: Mapping[str, Any] | None = None) -> QueryResult:
        text, started = _translated(sql), perf_counter()
        names = set(re.findall(r"\$(\w+)", text))
        try:
            self._con.execute(f"SET schema = '{Domain(domain).value}'")
            found = self._con.execute(text, {name: value for name, value in (params or {}).items() if name in names})
            columns, rows = [column[0] for column in found.description], found.fetchall()
        except duckdb.Error as exc:
            raise ConnectorError(f"{domain} query failed: {exc}") from exc
        return QueryResult(domain=Domain(domain), columns=columns, rows=[dict(zip(columns, row, strict=True)) for row in rows], row_count=len(rows), elapsed_ms=round((perf_counter() - started) * 1000, 3))

    def close(self) -> None:
        """Let go of the file; Windows cannot move or delete it while it is open."""
        self._con.close()


class ShopConnector:
    """The app's connector for one request about one shop: each domain has its file, opened read-only on first use.

    Every number of a shop comes through here, so this is where a plan is held against the files of today. It may have been
    made on files that have been replaced since: approved late, or approved once and asked again.
    """

    def __init__(self, files: Mapping[Domain, Path], scope: DataScope) -> None:
        self._files, self._scope = files, scope
        self._open: dict[Path, ShopDatabase] = {}

    def run_query(self, domain: Domain, sql: str, params: Mapping[str, Any] | None = None) -> QueryResult:
        path = self._files.get(Domain(domain))
        if path is None:  # own_data.py refuses these questions; this is the lock behind it
            raise ConnectorError(f"this shop's files cannot answer {domain}")
        params = self._held(Domain(domain), dict(params or {}))
        if path not in self._open:
            try:
                self._open[path] = ShopDatabase(duckdb.connect(str(path), read_only=True, config={"threads": 1}))
            except duckdb.Error as exc:
                raise ConnectorError(f"shop data is gone: {type(exc).__name__}") from exc
        return self._open[path].run_query(domain, sql, params)

    def _held(self, domain: Domain, params: dict[str, Any]) -> dict[str, Any]:
        """Return the values to run with, or refuse what the files do not hold: half a month or a missing channel would pass for a low number."""
        covered = self._scope.coverage.get(domain)
        if covered is None or not covered.covers(params["period_start"], params["period_end"]):
            raise ConnectorError(f"this shop's files do not hold the whole period of the {domain} query")
        if set(params.get("channels") or ()) - self._scope.channels:
            raise ConnectorError("this shop's files do not have the channel asked for")
        if "as_of_date" in params:
            params["as_of_date"] = self._scope.as_of  # refunds count up to the last day of these files, not of the ones the plan was made on
        return params

    def close(self) -> None:
        for database in self._open.values():
            database.close()
        self._open.clear()
