"""A03 (MVP1, dev-only): nối Planner (B02) → build_query_plan (B03) → connector (C) ra DomainResult thật.

Không đổi logic của B/C, chỉ ghép:
- SQL giữ bind `:param` tới lúc chạy; giá trị lấy từ `PlanBuildResult.bindings[query_id]`
  (`as_of_date` đã được `TemplateSelector.bind` đọc từ manifest).
- `est_cost = 0` chờ C06 (EXPLAIN thật); `validate_sql` dùng guard SELECT-only của connector.
- RBAC kiểm sau khi có plan (mới biết domain) nhưng TRƯỚC khi chạm DB.
"""

from collections.abc import Mapping
from time import perf_counter
from typing import Any, Protocol

from langchain_core.runnables import Runnable

from src.agents.plan_builder import QueryValidator, WriteNotAllowedError, build_query_plan
from src.agents.planner import PlannerTicket, analyze_ticket
from src.agents.query_registry import Domain
from src.agents.template_selector import BindValue, TemplateSelector
from src.models.schemas import DevRunResponse, DomainResult, PlannerStatus, QueryPlan, QueryPlanStatus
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
            rows=[[row[column] for column in raw.columns] for row in raw.rows],
            elapsed_ms=round(raw.elapsed_ms),
        ))
    return results


async def run_dev_pipeline(
    ticket: PlannerTicket,
    *,
    allowed_domains: frozenset[str],
    connector: Connector,
    llm: Runnable | None = None,
    selector: TemplateSelector | None = None,
    validator: QueryValidator | None = None,
) -> DevRunResponse:
    """Chạy Planner → build plan → RBAC → Executor cho 1 ticket.

    Args:
        ticket: Câu hỏi + grain / period_hint gửi cho Planner.
        allowed_domains: Domain Analyst được cấp.
        connector: Connector read-only để chạy query.
        llm: LLM classify cho Planner; `None` = provider thật theo config.
        selector: Ngân hàng SQL; `None` = manifest mặc định.
        validator: Validator SQL; `None` = `DevQueryValidator`.

    Returns:
        `status="ready"` kèm plan + `domain_results`; hoặc `needs_clarification` /
        `unsupported` / `too_broad` kèm `error`, không chạy query.

    Raises:
        PlannerError: Provider LLM lỗi hoặc trả JSON sai 2 lần.
        PlanBuildError: Lỗi kỹ thuật khi build plan (ngân hàng SQL / tham số sai).
        ForbiddenDomainsError: Thiếu quyền ≥ 1 domain của plan; chưa query gì.
    """
    run = await analyze_ticket(ticket, llm=llm)
    built = build_query_plan(
        run.analysis,
        validator=validator if validator is not None else DevQueryValidator(),
        max_rows_scanned=DEV_MAX_ROWS_SCANNED,
        selector=selector,
    )

    if built.status == PlannerStatus.NEEDS_CLARIFICATION:
        return DevRunResponse(status="needs_clarification", error=built.error)
    if built.status == PlannerStatus.UNSUPPORTED:
        return DevRunResponse(status="unsupported", error=built.error)
    if built.status == QueryPlanStatus.TOO_BROAD:
        return DevRunResponse(status="too_broad", plan=built.plan, error=built.error)

    plan = built.plan
    if plan is None or not plan.queries:
        raise ValueError("ready plan must contain queries")
    denied = [domain for domain in plan.domains if domain not in allowed_domains]
    if denied:
        raise ForbiddenDomainsError(denied)
    return DevRunResponse(status="ready", plan=plan, domain_results=execute_plan(plan, built.bindings, connector))
