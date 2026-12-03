from datetime import date

from scripts.report_data_coverage import summarise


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
