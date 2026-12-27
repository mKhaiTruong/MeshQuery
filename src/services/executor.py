"""Executor: chạy `PreparedQuery` của plan đã qua Gate 1 qua connector (C) ra `DomainResult` thật.

Chỉ `TicketService.decide_plan` (Gate 1 approve) gọi `execute_plan`; không còn đường chạy query
nào trước khi Analyst duyệt (route dev + `run_dev_pipeline` của A03 đã gỡ).
- RBAC kiểm ở service, TRƯỚC khi gọi `execute_plan`.
- SQL giữ bind `:param` tới lúc chạy; giá trị lấy từ `PlanBuildResult.bindings[query_id]`
  (`as_of_date` đã được `TemplateSelector.bind` đọc từ manifest).
- `est_cost = 0` chờ C06 (EXPLAIN thật); `validate_sql` dùng guard SELECT-only của connector.
"""

from collections.abc import Mapping
from time import perf_counter
from typing import Any, Protocol

from src.agents.plan_builder import QueryValidator, WriteNotAllowedError
from src.agents.query_registry import Domain
from src.agents.template_selector import BindValue
from src.models.schemas import DomainResult, QueryPlan
from src.services.db_connectors import ConnectorError, QueryResult, ReadOnlyQueryError, _select_statement

# est_cost luôn 0 (chờ C06) nên ngưỡng chỉ để thỏa điều kiện > 0 của build_query_plan.
DEV_MAX_ROWS_SCANNED = 1_000_000


class Connector(Protocol):
    """Phần của `ConnectorRegistry` mà Executor dùng (test thay bằng connector giả)."""

    def run_query(
        self,
        domain: Domain | str,
        sql: str,
        params: Mapping[str, Any] | None = None,
        max_rows: int | None = None,
    ) -> QueryResult:
        """Chạy 1 câu SELECT read-only và trả bảng kết quả."""
        ...


class ForbiddenDomainsError(Exception):
    """Analyst không được cấp đủ domain của plan (contract mục 1 #15)."""

    def __init__(self, denied_domains: list[Domain]):
        super().__init__(f"denied_domains={denied_domains}")
        self.denied_domains = denied_domains


class DevQueryValidator(QueryValidator):
    """Validate tạm cho MVP1: guard SELECT-only của connector, `est_cost = 0`."""

    def validate_sql(self, domain: Domain, sql: str) -> None:
        """Chặn SQL không phải đúng 1 câu SELECT.

        Raises:
            WriteNotAllowedError: SQL không qua guard SELECT-only → plan `unsupported`.
        """
        try:
            _select_statement(sql)  # tạm cho MVP1, thay bằng SQL Guard C06
        except ReadOnlyQueryError as exc:
            raise WriteNotAllowedError() from exc

    def estimate_rows(self, domain: Domain, sql: str, params: Mapping[str, BindValue]) -> int:
        """Trả 0 tới khi C06 có EXPLAIN thật."""
        return 0


def clean_name(name: str) -> str:
    """Make a campaign name one printable line: "Sale\\xa0Tết\\n" → "Sale Tết".

    Names are typed by people and exported by Excel. A line break could fake a whole line of a report ("- Tổng: 999 VND");
    a hard space, a tab or a joined emoji made the ROAS report refuse the data.
    """
    return " ".join("".join(" " if char.isspace() else char if char.isprintable() else "" for char in name).split())


def _table(raw: QueryResult) -> list[list[Any]]:
    """Return the rows in column order, campaign names cleaned; a campaign without a readable name goes by its id."""
    rows = [dict(row) for row in raw.rows]
    if "campaign_name" in raw.columns:
        for row in rows:
            if isinstance(row["campaign_name"], str):
                row["campaign_name"] = clean_name(row["campaign_name"]) or row.get("campaign_id")
    return [[row[column] for column in raw.columns] for row in rows]


def execute_plan(
    plan: QueryPlan,
    bindings: Mapping[str, Mapping[str, BindValue]],
    connector: Connector,
) -> list[DomainResult]:
    """Chạy từng `PreparedQuery` của plan qua connector, mỗi query ra 1 `DomainResult`.

    Lỗi của 1 nguồn (`ConnectorError`, gồm cả vượt giới hạn row) không làm hỏng cả lượt:
    query đó thành `status="source_error"`, các query khác vẫn chạy.

    Args:
        plan: Plan đã build, `queries` giữ SQL với bind `:param`.
        bindings: Giá trị bind theo `query_id`, lấy từ `PlanBuildResult.bindings`.
        connector: Connector read-only (thường là `ConnectorRegistry`).

    Returns:
        Danh sách theo đúng thứ tự `plan.queries`, vd
        `[DomainResult(query_id="q_mkt_1", status="ok", columns=["period", ...], rows=[["2026-10", ...]])]`.

    Raises:
        KeyError: Thiếu bindings của 1 `query_id` (bug ghép nối, không phải lỗi nguồn).
    """
    results = []
    for query in plan.queries:
        params = bindings[query.query_id]
        started = perf_counter()
        try:
            raw = connector.run_query(query.domain, query.sql, params=params)
        except ConnectorError:
            elapsed = round((perf_counter() - started) * 1000)
            results.append(DomainResult(
                query_id=query.query_id, domain=query.domain, status="source_error",
                columns=[], rows=[], elapsed_ms=elapsed,
            ))
            continue
        results.append(DomainResult(
            query_id=query.query_id,
            domain=query.domain,
            status="ok",
            columns=raw.columns,
            rows=_table(raw),
            elapsed_ms=round(raw.elapsed_ms),
        ))
    return results
