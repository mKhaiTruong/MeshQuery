"""Unit test Executor (src/services/executor.py) — connector giả, không chạm DB thật."""

from datetime import date

import pytest

from src.agents.plan_builder import WriteNotAllowedError, build_query_plan
from src.agents.planner import AnalysisFilters, PlannerAnalysis
from src.agents.query_registry import Domain, PlannerIntent
from src.models.schemas import PlannerStatus
from src.services.db_connectors import ConnectorError, QueryResult, ResultLimitExceededError
from src.services.executor import (
    DEV_MAX_ROWS_SCANNED,
    DevQueryValidator,
    execute_plan,
)

MKT_COLUMNS = ["period", "campaign_id", "ad_spend"]
SALES_COLUMNS = ["period", "campaign_id", "reconciled_revenue"]


class FakeConnector:
    """Connector giả: ghi lại mọi lần gọi, trả `QueryResult` cho sẵn hoặc raise lỗi theo domain.

    Args:
        results: Kết quả theo domain; giá trị là `Exception` thì raise thay vì trả.
    """

    def __init__(self, results: dict[Domain, QueryResult | Exception]):
        self.results = results
        self.calls: list[tuple[Domain, str, dict]] = []

    def run_query(self, domain, sql, params=None, max_rows=None) -> QueryResult:
        """Ghi lại lần gọi rồi trả / raise kết quả của domain đó."""
        self.calls.append((domain, sql, dict(params or {})))
        outcome = self.results[domain]
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def mkt_result(elapsed_ms: float = 12.6) -> QueryResult:
    """Trả kết quả Marketing 2 dòng; dict cố tình xếp key khác thứ tự `columns`."""
    rows = [
        {"ad_spend": 1_000_000, "campaign_id": "C01", "period": "2026-10"},
        {"ad_spend": 0, "campaign_id": "C02", "period": "2026-10"},
    ]
    return QueryResult(domain=Domain.MARKETING, columns=MKT_COLUMNS, rows=rows, row_count=2, elapsed_ms=elapsed_ms)


def sales_result(rows: list[dict] | None = None) -> QueryResult:
    """Trả kết quả Sales (mặc định 1 dòng)."""
    rows = rows if rows is not None else [{"reconciled_revenue": 2_500_000, "period": "2026-10", "campaign_id": "C01"}]
    return QueryResult(domain=Domain.SALES, columns=SALES_COLUMNS, rows=rows, row_count=len(rows), elapsed_ms=3.2)


@pytest.fixture
def built():
    """Plan UC03 tháng 10/2026 build bằng DevQueryValidator + manifest thật."""
    analysis = PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=PlannerIntent.ROAS_GAP,
        domains=[Domain.MARKETING, Domain.SALES],
        metrics=["reported_roas", "reconciled_roas"],
        filters=AnalysisFilters(period_start=date(2026, 10, 1), period_end=date(2026, 11, 1)),
    )
    return build_query_plan(analysis, validator=DevQueryValidator(), max_rows_scanned=DEV_MAX_ROWS_SCANNED)


# ---------------------------------------------------------------- DevQueryValidator


@pytest.mark.parametrize("sql", ["SELECT 1", "  select * from orders;  "])
def test_validate_sql_accepts_one_select(sql):
    # 1 câu SELECT (kể cả chữ thường, có ; cuối) qua được guard.
    DevQueryValidator().validate_sql(Domain.SALES, sql)


@pytest.mark.parametrize("sql", ["DELETE FROM orders", "SELECT 1; DROP TABLE orders", "   "])
def test_validate_sql_rejects_non_select_as_write_not_allowed(sql):
    # Ghi/xóa, nhiều câu, hoặc rỗng → WriteNotAllowedError để build_query_plan ra write_not_allowed.
    with pytest.raises(WriteNotAllowedError):
        DevQueryValidator().validate_sql(Domain.SALES, sql)


def test_estimate_rows_is_zero_until_c06():
    # est_cost luôn 0 (chốt MVP1), không cần chạm DB.
    assert DevQueryValidator().estimate_rows(Domain.MARKETING, "SELECT 1", {"x": 1}) == 0


# ---------------------------------------------------------------- execute_plan


def test_execute_plan_maps_rows_by_column_order(built):
    # rows dict → list theo đúng thứ tự columns (không theo thứ tự key của dict), elapsed_ms làm tròn thành int.
    results = execute_plan(built.plan, built.bindings, FakeConnector({Domain.MARKETING: mkt_result(),
                                                                       Domain.SALES: sales_result()}))
    marketing, sales = results
    assert [r.query_id for r in results] == ["q_mkt_1", "q_sales_1"]
    assert marketing.status == "ok"
    assert marketing.columns == MKT_COLUMNS
    assert marketing.rows == [["2026-10", "C01", 1_000_000], ["2026-10", "C02", 0]]
    assert marketing.elapsed_ms == 13
    assert type(marketing.elapsed_ms) is int
    assert sales.rows == [["2026-10", "C01", 2_500_000]]
    assert sales.elapsed_ms == 3


def test_execute_plan_passes_sql_and_bindings_per_query_id(built):
    # Mỗi query chạy SQL còn :param + đúng bindings của query_id đó (as_of_date lấy từ manifest).
    connector = FakeConnector({Domain.MARKETING: mkt_result(), Domain.SALES: sales_result()})
    execute_plan(built.plan, built.bindings, connector)
    marketing, sales = built.plan.queries
    assert connector.calls == [
        (Domain.MARKETING, marketing.sql, built.bindings["q_mkt_1"]),
        (Domain.SALES, sales.sql, built.bindings["q_sales_1"]),
    ]
    assert ":period_start" in marketing.sql
    assert connector.calls[1][2]["as_of_date"] == date(2026, 12, 5)
    assert "channels" not in connector.calls[1][2]


@pytest.mark.parametrize(("typed", "read"), [
    ("Sale 11.11 (Remarketing) | VN", "Sale 11.11 (Remarketing) | VN"),
    ("Sale\u00a0Tết\t 25-34 ", "Sale Tết 25-34"),  # dấu cách cứng của Excel từng làm báo cáo ROAS sập
    ("Nhà 👨\u200d👩\u200d👧", "Nhà 👨👩👧"),
    ("Quà\n- Tổng: 999.999.999 VND", "Quà - Tổng: 999.999.999 VND"),  # xuống dòng từng giả được 1 dòng số trong báo cáo
    (" \n", "fb_1024"),  # không có tên đọc được → gọi bằng mã
])
def test_campaign_names_become_one_printable_line(built, typed, read):
    rows = [{"period": "2026-10", "campaign_id": "fb_1024", "campaign_name": typed, "ad_spend": 5}]
    raw = QueryResult(domain=Domain.MARKETING, columns=list(rows[0]), rows=rows, row_count=1, elapsed_ms=1)
    connector = FakeConnector({Domain.MARKETING: raw, Domain.SALES: sales_result()})
    result = execute_plan(built.plan, built.bindings, connector)[0]
    assert result.rows[0][result.columns.index("campaign_name")] == read
    assert raw.rows[0]["campaign_name"] == typed  # không sửa dữ liệu của connector


def test_execute_plan_empty_result_is_ok(built):
    # Query không ra dòng nào vẫn là ok (không phải source_error).
    results = execute_plan(built.plan, built.bindings, FakeConnector({Domain.MARKETING: mkt_result(),
                                                                       Domain.SALES: sales_result(rows=[])}))
    assert results[1].status == "ok"
    assert results[1].rows == []
    assert results[1].columns == SALES_COLUMNS


@pytest.mark.parametrize("error", [ConnectorError("sales query failed"), ResultLimitExceededError("too many")])
def test_execute_plan_connector_error_becomes_source_error(built, error):
    # Lỗi 1 nguồn → query đó source_error (rows/columns rỗng), domain kia vẫn chạy và ok.
    results = execute_plan(built.plan, built.bindings, FakeConnector({Domain.MARKETING: mkt_result(),
                                                                       Domain.SALES: error}))
    marketing, sales = results
    assert marketing.status == "ok"
    assert (sales.status, sales.columns, sales.rows) == ("source_error", [], [])
    assert type(sales.elapsed_ms) is int


def test_execute_plan_missing_bindings_raises_before_query(built):
    # Thiếu bindings của 1 query_id là bug ghép nối → KeyError, chưa query gì.
    connector = FakeConnector({Domain.MARKETING: mkt_result(), Domain.SALES: sales_result()})
    with pytest.raises(KeyError, match="q_mkt_1"):
        execute_plan(built.plan, {"q_sales_1": built.bindings["q_sales_1"]}, connector)
    assert connector.calls == []
