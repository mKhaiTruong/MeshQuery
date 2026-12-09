import logging
import time
from datetime import date

from scripts.report_data_coverage import summarise
from src.agents.query_registry import Domain
from src.config import get_settings
from src.services.db_connectors import ConnectorError, QueryResult, check_data_coverage


def month(period, first, last):
    return {
        "period": period, "first_date": date.fromisoformat(first), "last_date": date.fromisoformat(last),
        "source_row_count": 1, "campaign_count": 1,
    }


def test_coverage_reports_internal_gaps_not_just_min_max():
    report = summarise("marketing", [
        month("2026-11", "2026-11-01", "2026-11-08"),
        month("2026-08", "2026-08-05", "2026-08-09"),
    ])
    assert report["nonempty_months"] == ["2026-08", "2026-11"]
    assert report["missing_months_between_bounds"] == ["2026-09", "2026-10"]
    assert (report["first_date"], report["last_date"]) == (date(2026, 8, 5), date(2026, 11, 8))


def test_coverage_handles_empty_source_without_inventing_dates():
    report = summarise("sales", [])
    assert report["first_date"] is report["last_date"] is None
    assert report["nonempty_months"] == report["missing_months_between_bounds"] == []
    assert report["date_basis"] == "orders.order_date"


def test_coverage_detects_missing_month_across_year_boundary():
    report = summarise("sales", [
        month("2026-11", "2026-11-01", "2026-11-09"),
        month("2027-02", "2027-02-02", "2027-02-02"),
    ])
    assert report["missing_months_between_bounds"] == ["2026-12", "2027-01"]


# ----- Kiểm coverage lúc khởi động: tháng thật trong DB vs catalog/data_products.yaml (2026-08 → 2026-11) -----

def _db_settings(**changes):
    """Return settings with both readers configured (password set), as on a real deploy."""
    return get_settings().model_copy(
        update={"marketing_db_reader_password": "x", "sales_db_reader_password": "x", **changes},
    )


def _fake_reader(periods_by_domain):
    """Build a read-only runner that answers the coverage SQL with the given "YYYY-MM" periods."""
    def run(domain, sql):
        assert sql.lstrip().upper().startswith("SELECT")
        rows = [{"period": period} for period in periods_by_domain[domain]]
        return QueryResult(domain=domain, columns=["period"], rows=rows, row_count=len(rows), elapsed_ms=0.0)
    return run


SEED_MONTHS = ["2026-08", "2026-09", "2026-10", "2026-11"]


async def test_startup_coverage_matches_catalog(caplog):
    # Kiểm tra DB có đúng tháng 08–11/2026 cho cả 2 domain → log info data_coverage_ok, không warning.
    caplog.set_level(logging.INFO, logger="ai20k.data_coverage")
    reader = _fake_reader({Domain.MARKETING: SEED_MONTHS, Domain.SALES: SEED_MONTHS})

    outcomes = await check_data_coverage(_db_settings(), run_query=reader)

    assert outcomes == {Domain.MARKETING: "ok", Domain.SALES: "ok"}
    assert "data_coverage_ok domain=marketing months=2026-08..2026-11" in caplog.text
    assert not [record for record in caplog.records if record.levelno >= logging.WARNING]


async def test_startup_coverage_mismatch_logs_declared_and_observed(caplog):
    # Kiểm tra DB sales có thêm tháng 7 (lệch yaml) → warning data_coverage_mismatch kèm declared / observed.
    reader = _fake_reader({Domain.MARKETING: SEED_MONTHS, Domain.SALES: ["2026-07", *SEED_MONTHS]})

    outcomes = await check_data_coverage(_db_settings(), run_query=reader)

    assert outcomes == {Domain.MARKETING: "ok", Domain.SALES: "mismatch"}
    assert ("data_coverage_mismatch domain=sales declared=2026-08..2026-11 observed=2026-07..2026-11"
            in caplog.text)


async def test_startup_coverage_db_error_or_timeout_does_not_raise(caplog):
    # Kiểm tra DB lỗi (marketing) và quá timeout (sales) → warning data_coverage_check_failed, không raise.
    def reader(domain, sql):
        if domain is Domain.MARKETING:
            raise ConnectorError("marketing query failed")
        time.sleep(0.3)
        return _fake_reader({Domain.SALES: SEED_MONTHS})(domain, sql)

    outcomes = await check_data_coverage(_db_settings(), run_query=reader, timeout=0.05)

    assert outcomes == {Domain.MARKETING: "failed", Domain.SALES: "failed"}
    assert "data_coverage_check_failed domain=marketing error=ConnectorError" in caplog.text
    assert "data_coverage_check_failed domain=sales error=TimeoutError" in caplog.text


async def test_startup_coverage_without_db_is_skipped_silently(caplog):
    # Kiểm tra không cấu hình DB reader (password rỗng: test / local mock) → không query, không log gì.
    caplog.set_level(logging.DEBUG, logger="ai20k.data_coverage")
    settings = get_settings().model_copy(update={"marketing_db_reader_password": "", "sales_db_reader_password": ""})

    def reader(domain, sql):
        raise AssertionError("must not query without a configured DB")

    assert await check_data_coverage(settings, run_query=reader) == {}
    assert "data_coverage" not in caplog.text
