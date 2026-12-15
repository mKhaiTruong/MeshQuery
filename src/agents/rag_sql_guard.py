"""SQL Guard for RAG-SQL drafts (layer 5): parse the LLM's SQL with sqlglot and allow only safe reads.

A template SQL is written by us; a RAG-SQL draft is written by an LLM, so it gets a stricter check
before it reaches the Analyst queue (the connector's own ``_select_statement`` regex stays as a last edge):

- exactly one statement, the root is a plain ``SELECT`` (CTEs allowed; no UNION, no ``SELECT INTO``,
  no ``FOR UPDATE``, no DML / DDL anywhere in the tree, e.g. a ``DELETE … RETURNING`` inside a CTE);
- tables: only the draft's domain, read from ``db/<domain>/init/00_schema.sql`` (one source of truth),
  schema empty or ``public``; CTE names are allowed as tables;
- columns: schema columns of that domain, or aliases the query itself defines;
- functions: an allowlist of aggregate / date / math functions (``pg_sleep``, ``pg_read_file``,
  ``current_setting``, ``dblink``, ``generate_series`` … are rejected);
- a literal ``LIMIT`` between 1 and ``MAX_DRAFT_ROWS`` on the outer query.

Values must be bind parameters (``:name``); they parse as placeholders and are not checked here.
"""

from __future__ import annotations

from functools import cache
from pathlib import Path

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from src.agents.plan_builder import WriteNotAllowedError
from src.agents.query_registry import Domain

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "db"
MAX_DRAFT_ROWS = 1000

# sqlglot class names (Postgres dialect) of the functions an analytics draft may call.
ALLOWED_FUNCTIONS = frozenset({
    "Sum", "Count", "Avg", "Min", "Max", "Coalesce", "Nullif", "Round", "Abs", "Greatest", "Least",
    "Extract", "Cast", "TryCast", "Case", "If", "TimeToStr", "TimestampTrunc", "DateTrunc", "Lower", "Upper",
    "RowNumber", "Rank", "DenseRank", "Lag", "Lead", "Div", "Floor", "Ceil",
})
ALLOWED_ANONYMOUS = frozenset({"all", "any"})  # ``x <> ALL(CAST(:channels AS text[]))`` parses as a call
FORBIDDEN_NODES = tuple(
    getattr(exp, name) for name in (
        "Insert", "Update", "Delete", "Merge", "Create", "Drop", "Alter", "TruncateTable", "Command",
        "Copy", "Grant", "Into", "Lock", "Union", "Intersect", "Except", "Set", "Pragma",
    ) if hasattr(exp, name)
)


class RagSqlRejectedError(WriteNotAllowedError):
    """The draft is not a safe read; ``reason`` is a short code for logs / monitor (no SQL inside)."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@cache
def domain_schema(domain: Domain) -> dict[str, frozenset[str]]:
    """``{table: columns}`` parsed from ``db/<domain>/init/00_schema.sql``."""
    ddl = (SCHEMA_DIR / domain.value / "init" / "00_schema.sql").read_text(encoding="utf-8")
    tables = {}
    for statement in sqlglot.parse(ddl, read="postgres"):
        if isinstance(statement, exp.Create) and statement.kind == "TABLE":
            schema = statement.this
            tables[schema.this.name] = frozenset(c.name for c in schema.expressions if isinstance(c, exp.ColumnDef))
    if not tables:
        raise RuntimeError(f"no CREATE TABLE in {domain.value} schema")
    return tables


def check_rag_sql(domain: Domain, sql: str) -> None:
    """Raise ``RagSqlRejectedError`` unless ``sql`` is one safe, bounded SELECT on ``domain``'s tables."""
    try:
        statements = [s for s in sqlglot.parse(sql, read="postgres") if s is not None]
    except SqlglotError as exc:
        raise RagSqlRejectedError("parse_error") from exc
    if len(statements) != 1:
        raise RagSqlRejectedError("not_one_statement")
    tree = statements[0]
    if not isinstance(tree, exp.Select):
        raise RagSqlRejectedError("not_select")
    if any(True for _ in tree.find_all(*FORBIDDEN_NODES)):
        raise RagSqlRejectedError("write_or_set_operation")

    schema = domain_schema(domain)
    cte_names = {cte.alias_or_name for cte in tree.find_all(exp.CTE)}
    for table in tree.find_all(exp.Table):
        if not table.name:  # table function, e.g. FROM generate_series(…): caught by the function check
            continue
        if table.catalog or table.db not in ("", "public"):
            raise RagSqlRejectedError("schema_not_allowed")
        if table.name not in schema and table.name not in cte_names:
            raise RagSqlRejectedError("table_not_allowed")

    known_columns = set().union(*schema.values())
    known_columns |= {alias.alias for alias in tree.find_all(exp.Alias)}
    known_columns |= {col.name for table_alias in tree.find_all(exp.TableAlias) for col in table_alias.columns}
    for column in tree.find_all(exp.Column):
        if column.name not in known_columns:
            raise RagSqlRejectedError("column_not_allowed")

    for func in tree.find_all(exp.Func):
        if isinstance(func, exp.Connector):  # AND / OR are Func subclasses in sqlglot
            continue
        if isinstance(func, exp.Anonymous):
            if func.name.casefold() not in ALLOWED_ANONYMOUS:
                raise RagSqlRejectedError("function_not_allowed")
        elif type(func).__name__ not in ALLOWED_FUNCTIONS:
            raise RagSqlRejectedError("function_not_allowed")

    limit = tree.args.get("limit")
    value = limit.expression if limit is not None else None
    if not (isinstance(value, exp.Literal) and not value.is_string and value.this.isdigit()):
        raise RagSqlRejectedError("limit_missing")
    if not 1 <= int(value.this) <= MAX_DRAFT_ROWS:
        raise RagSqlRejectedError("limit_too_large")
