"""PostgreSQL AST and EXPLAIN validation for the Planner eval runner."""

import json
import re
from collections.abc import Iterator, Mapping

from pglast.parser import ParseError, parse_sql_json
from sqlalchemy import text
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import SQLAlchemyError

from src.agents.plan_builder import QueryValidator, WriteNotAllowedError
from src.agents.query_registry import Domain
from src.agents.template_selector import BindValue
from src.services.db_connectors import ConnectorRegistry

TABLES = {
    Domain.MARKETING: {"ad_spend", "campaigns"},
    Domain.SALES: {"orders", "order_attribution", "refunds"},
}
FUNCTIONS = {"sum", "to_char"}
EXPLAIN_PREFIX = "EXPLAIN (FORMAT JSON, ANALYZE FALSE) "


class PostgresValidationError(RuntimeError):
    """A diagnostic safe to include in the eval trace."""


def _ast_nodes(value: object) -> Iterator[tuple[str, dict]]:
    if isinstance(value, dict):
        for key, child in value.items():
            if isinstance(child, dict):
                yield key, child
            yield from _ast_nodes(child)
    elif isinstance(value, list):
        for child in value:
            yield from _ast_nodes(child)


def _estimated_scan_rows(node: dict) -> int:
    own_rows = 0
    if "Relation Name" in node:
        own_rows = node["Plan Rows"]
        if type(own_rows) is not int or own_rows < 0:
            raise ValueError("Invalid Plan Rows")
    return own_rows + sum(_estimated_scan_rows(child) for child in node.get("Plans", []))


class PostgresQueryValidator(QueryValidator):
    """Validate bundled templates and estimate scans through the reader engines."""

    def __init__(self, connectors: ConnectorRegistry):
        self.connectors = connectors
        self.ast_checks: list[dict] = []
        self.explain_checks: list[dict] = []
        self._validated: dict[tuple[Domain, str], frozenset[str]] = {}

    def validate_sql(self, domain: Domain, sql: str) -> None:
        check = {"domain": domain, "status": "failed"}
        self.ast_checks.append(check)
        if re.search(r"\$\d+", sql):
            raise PostgresValidationError(f"{domain}: use named SQLAlchemy bindings in the template")
        compiled = text(sql).compile(dialect=postgresql.dialect(paramstyle="numeric_dollar"))
        try:
            statements = json.loads(parse_sql_json(str(compiled)))["stmts"]
        except ParseError as exc:
            raise PostgresValidationError(f"{domain}: SQL template failed PostgreSQL AST parsing") from exc
        if len(statements) != 1 or "SelectStmt" not in statements[0]["stmt"]:
            raise WriteNotAllowedError()

        parameter_refs = set()
        for kind, node in _ast_nodes(statements[0]["stmt"]):
            if kind.endswith("Stmt") and kind != "SelectStmt":
                raise WriteNotAllowedError()
            if kind == "SelectStmt" and (node.get("intoClause") or node.get("lockingClause")):
                raise WriteNotAllowedError()
            if kind == "RangeVar" and (
                node.get("catalogname") or node.get("schemaname") not in {None, "public"}
                or node["relname"] not in TABLES[domain]
            ):
                raise WriteNotAllowedError()
            if kind == "FuncCall":
                names = [name["String"]["sval"] for name in node["funcname"]]
                if names[:-1] not in ([], ["pg_catalog"]) or names[-1] not in FUNCTIONS:
                    raise WriteNotAllowedError()
            if kind == "ParamRef":
                parameter_refs.add(node["number"])

        if parameter_refs != set(range(1, len(compiled.positiontup) + 1)):
            raise PostgresValidationError(f"{domain}: SQL bindings do not match PostgreSQL AST parameters")
        self._validated[domain, sql] = frozenset(compiled.params)
        check["status"] = "passed"

    def estimate_rows(self, domain: Domain, sql: str, params: Mapping[str, BindValue]) -> int:
        check = {"domain": domain, "status": "failed"}
        self.explain_checks.append(check)
        if self._validated.get((domain, sql)) != params.keys():
            raise PostgresValidationError(f"{domain}: SQL or bindings differ from the validated AST")
        try:
            with self.connectors.engine(domain).connect() as conn, conn.begin():
                conn.exec_driver_sql("SET TRANSACTION READ ONLY")
                conn.exec_driver_sql("SET LOCAL search_path TO pg_catalog, public")
                payload = conn.execute(text(EXPLAIN_PREFIX + sql), dict(params)).scalar_one()
        except SQLAlchemyError as exc:
            sqlstate = getattr(getattr(exc, "orig", None), "pgcode", None)
            detail = f" (SQLSTATE {sqlstate})" if sqlstate else ""
            raise PostgresValidationError(
                f"{domain}: PostgreSQL EXPLAIN failed{detail}. Check the server, reader credentials, and seeded schema."
            ) from exc

        try:
            if isinstance(payload, str):
                payload = json.loads(payload)
            rows = _estimated_scan_rows(payload[0]["Plan"])
        except (IndexError, KeyError, TypeError, ValueError) as exc:
            raise PostgresValidationError(f"{domain}: invalid EXPLAIN JSON response") from exc

        check.update(status="passed", rows_scanned=rows, explain=payload)
        return rows
