"""build_filter_table (lọc theo ngưỡng + sort) và writer tất định render / validate_filter_summary của filter_metric."""

from decimal import Decimal

import pytest

from src.models.schemas import QueryPlan
from src.services.filter_report import render_filter_summary, validate_filter_summary
from src.services.metric_evidence import MetricEvidenceError, build_filter_table, filter_threshold
from tests.test_services.test_metric_evidence import make_plan, marketing_result
from tests.test_services.test_rank_report import ROWS


def filter_plan(metric, operator, value, unit):
    """Plan filter_metric thật (qua validator QueryPlan), dựng từ make_plan rồi thay op cuối."""
    data = make_plan(metric).model_dump(mode="json")
    data["operations"][-1] = {
        "op": "filter_metric", "args": {"metric": metric, "operator": operator, "value": value, "unit": unit},
    }
    return QueryPlan.model_validate(data)


def kept(metric, operator, value, unit, rows=ROWS):
    table = build_filter_table(filter_plan(metric, operator, value, unit), [marketing_result(rows)])
    return [(row.campaign_id, row.value) for row in table.rows]


# ----- build_filter_table -----
# ROWS: fb_1 spend 300 (ROAS 3.00), gg_1 100 (3.00), tt_1 200 (0.50), zz_0 0 (ROAS None).


def test_raw_metric_keeps_matching_rows_highest_first():
    assert kept("ad_spend", "gte", "150", "VND") == [("fb_1", Decimal("300")), ("tt_1", Decimal("200"))]
    assert kept("ad_spend", "eq", "100", "VND") == [("gg_1", Decimal("100"))]


def test_raw_zero_is_a_value_and_can_match():
    assert kept("ad_spend", "lt", "150", "VND") == [("gg_1", Decimal("100")), ("zz_0", Decimal("0"))]


def test_roas_drops_none_and_breaks_ties_by_campaign_id():
    assert kept("reported_roas", "gte", "3", "ratio") == [("fb_1", Decimal("3.00")), ("gg_1", Decimal("3.00"))]
    # zz_0 không có ROAS (spend 0) → không lọt vào kể cả với "nhỏ hơn".
    assert kept("reported_roas", "lt", "1", "ratio") == [("tt_1", Decimal("0.50"))]


def test_roas_compares_on_rounded_value():
    # 499 / 200 = 2.495 → làm tròn 2.50: không "nhỏ hơn 2.5", nhưng "không quá 2.5".
    rows = [["2026-10", "ab_1", "AB", "google", 200, 499]]
    assert kept("reported_roas", "lt", "2.5", "ratio", rows) == []
    assert kept("reported_roas", "lte", "2.5", "ratio", rows) == [("ab_1", Decimal("2.50"))]


@pytest.mark.parametrize(
    ("plan", "message"),
    [
        (make_plan("ad_spend"), "filter_metric_operation_required"),
        (filter_plan("ad_spend", "ne", "100", "VND"), "invalid_filter_args"),
        (filter_plan("ad_spend", "gt", 100, "VND"), "invalid_filter_args"),  # value phải là chuỗi Decimal
        (filter_plan("ad_spend", "gt", "abc", "VND"), "invalid_filter_args"),
        (filter_plan("ad_spend", "gt", "NaN", "VND"), "invalid_filter_args"),
        (filter_plan("ad_spend", "gt", "100", "ratio"), "invalid_filter_args"),  # unit lệch metric
        (filter_plan("reported_roas", "gt", "2", "VND"), "invalid_filter_args"),
    ],
)
def test_invalid_filter_plan_raises(plan, message):
    with pytest.raises(MetricEvidenceError, match=message):
        build_filter_table(plan, [marketing_result(ROWS)])


def test_threshold_is_parsed_as_decimal():
    assert filter_threshold(filter_plan("ad_spend", "gte", "20000000", "VND")) == ("gte", Decimal("20000000"))


# ----- render / validate -----


def _render(metric, operator, value, unit, rows=ROWS):
    plan = filter_plan(metric, operator, value, unit)
    table = build_filter_table(plan, [marketing_result(rows)])
    return table, render_filter_summary(table, operator=operator, threshold=Decimal(value))


def test_render_lists_matching_campaigns_with_condition():
    _, text = _render("ad_spend", "gte", "150", "VND")
    assert text == (
        "Chi phí quảng cáo kỳ 2026-10, 2 chiến dịch có giá trị từ 150 VND trở lên:\n"
        "- FB A (fb_1): 300 VND\n"
        "- TT C (tt_1): 200 VND"
    )


@pytest.mark.parametrize(
    ("operator", "condition"),
    [("gt", "lớn hơn 2.5 lần"), ("lt", "nhỏ hơn 2.5 lần"), ("lte", "không quá 2.5 lần"), ("eq", "bằng 2.5 lần")],
)
def test_render_condition_wording(operator, condition):
    _, text = _render("reported_roas", operator, "2.5", "ratio")
    assert condition in text.split("\n")[0]


def test_render_no_match():
    _, text = _render("ad_spend", "gt", "1000", "VND")
    assert text == "Chi phí quảng cáo kỳ 2026-10: không có chiến dịch nào có giá trị lớn hơn 1.000 VND."


def test_validate_accepts_exact_render_and_rejects_changed_number_or_condition():
    table, text = _render("ad_spend", "gte", "150", "VND")
    ok = {"operator": "gte", "threshold": Decimal("150")}
    assert validate_filter_summary(f"\n{text}  ", table, **ok).passed
    wrong_number = validate_filter_summary(text.replace("200 VND", "220 VND"), table, **ok)
    assert (wrong_number.passed, wrong_number.code) == (False, "unsupported_claim")
    assert not validate_filter_summary(text.replace("150 VND", "100 VND"), table, **ok).passed
