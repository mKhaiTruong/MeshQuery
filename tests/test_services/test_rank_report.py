"""build_rank_table (sort + cắt limit) và writer tất định render / validate_rank_summary của rank_metric."""

from decimal import Decimal

import pytest

from src.models.schemas import MetricRow, QueryPlan
from src.services.metric_evidence import MetricEvidenceError, build_rank_table
from src.services.rank_report import campaign_labels, render_rank_summary, validate_rank_summary
from tests.test_services.test_metric_evidence import SALES_ROWS, make_plan, marketing_result, sales_result

# fb_1 và gg_1 cùng ROAS 3.00 (tie); zz_0 spend 0 → ROAS None, nhưng ad_spend 0 vẫn là giá trị hợp lệ.
ROWS = [
    ["2026-10", "fb_1", "FB A", "facebook", 300, 900],
    ["2026-10", "gg_1", "GG B", "google", 100, 300],
    ["2026-10", "tt_1", "TT C", "tiktok", 200, 100],
    ["2026-10", "zz_0", "ZZ D", "google", 0, 50],
]


def rank_plan(metric, limit, direction):
    """Plan rank_metric thật (qua validator QueryPlan), dựng từ make_plan rồi thay op cuối."""
    data = make_plan(metric).model_dump(mode="json")
    data["operations"][-1] = {"op": "rank_metric", "args": {"metric": metric, "limit": limit, "direction": direction}}
    return QueryPlan.model_validate(data)


def ranked(metric, limit, direction, results=None):
    table = build_rank_table(rank_plan(metric, limit, direction), results or [marketing_result(ROWS)])
    return [(row.campaign_id, row.value) for row in table.rows]


# ----- build_rank_table -----


def test_desc_keeps_highest_values_up_to_limit():
    assert ranked("ad_spend", 2, "desc") == [("fb_1", Decimal("300")), ("tt_1", Decimal("200"))]


def test_asc_keeps_zero_spend_for_raw_metric():
    assert ranked("ad_spend", 3, "asc") == [("zz_0", Decimal("0")), ("gg_1", Decimal("100")), ("tt_1", Decimal("200"))]


def test_roas_drops_none_and_breaks_ties_by_campaign_id():
    # fb_1 = gg_1 = 3.00 → fb_1 trước (campaign_id tăng dần); zz_0 (spend 0) bị bỏ khỏi xếp hạng.
    assert ranked("reported_roas", 2, "desc") == [("fb_1", Decimal("3.00")), ("gg_1", Decimal("3.00"))]
    assert ranked("reported_roas", 5, "asc") == [
        ("tt_1", Decimal("0.50")), ("fb_1", Decimal("3.00")), ("gg_1", Decimal("3.00")),
    ]


def test_sales_only_metric_ranks_sales_campaigns():
    assert ranked("reconciled_revenue", 1, "desc", [sales_result(SALES_ROWS)]) == [("fb_1024", Decimal("400.25"))]


@pytest.mark.parametrize(
    ("plan", "message"),
    [
        (make_plan("ad_spend"), "rank_metric_operation_required"),
        (rank_plan("ad_spend", 0, "desc"), "invalid_rank_args"),
        (rank_plan("ad_spend", 101, "desc"), "invalid_rank_args"),
        (rank_plan("ad_spend", 2, "up"), "invalid_rank_args"),
    ],
)
def test_invalid_rank_plan_raises(plan, message):
    with pytest.raises(MetricEvidenceError, match=message):
        build_rank_table(plan, [marketing_result(ROWS)])


def test_rank_rejects_rows_like_metric_evidence():
    rows = [["2026-09", "fb_1", "x", "fb", 100, 200]]
    with pytest.raises(MetricEvidenceError, match="period_mismatch"):
        build_rank_table(rank_plan("ad_spend", 1, "desc"), [marketing_result(rows)])


# ----- render / validate -----


def _render(metric, limit, direction, results=None):
    table = build_rank_table(rank_plan(metric, limit, direction), results or [marketing_result(ROWS)])
    return table, render_rank_summary(table, limit=limit, direction=direction)


def test_render_lists_ranked_campaigns_with_unit():
    _, text = _render("ad_spend", 2, "desc")
    assert text == (
        "Chi phí quảng cáo kỳ 2026-10, 2 chiến dịch cao nhất:\n"
        "1. FB A: 300 VND\n"
        "2. TT C: 200 VND"
    )


def test_render_roas_notes_fewer_campaigns_than_limit():
    _, text = _render("reported_roas", 5, "asc")
    assert text == (
        "Reported ROAS kỳ 2026-10, 5 chiến dịch thấp nhất:\n"
        "1. TT C: 0.50 lần\n"
        "2. FB A: 3.00 lần\n"
        "3. GG B: 3.00 lần\n"
        "Chỉ 3 chiến dịch có giá trị để xếp hạng."
    )


def test_render_without_marketing_name_uses_campaign_id():
    _, text = _render("reconciled_revenue", 1, "desc", [sales_result(SALES_ROWS)])
    assert text.endswith("1. fb_1024: 400 VND")


def test_render_empty_period():
    _, text = _render("ad_spend", 3, "desc", [marketing_result([])])
    assert text == "Chi phí quảng cáo kỳ 2026-10: không có chiến dịch nào có giá trị để xếp hạng."


def test_validate_accepts_exact_render_and_rejects_changed_number_or_order():
    table, text = _render("ad_spend", 2, "desc")
    assert validate_rank_summary(f"  {text}\n", table, limit=2, direction="desc").passed
    wrong_number = validate_rank_summary(text.replace("300 VND", "350 VND"), table, limit=2, direction="desc")
    assert (wrong_number.passed, wrong_number.code) == (False, "unsupported_claim")
    lines = text.split("\n")
    swapped = "\n".join([lines[0], lines[2], lines[1]])
    assert not validate_rank_summary(swapped, table, limit=2, direction="desc").passed


def test_a_campaign_called_like_a_sum_keeps_its_id():
    """"- Tổng: 5 VND" của một chiến dịch tên "Tổng" đọc y như dòng tổng của báo cáo."""
    rows = [MetricRow(campaign_id=f"c{index}", campaign_name=name) for index, name in enumerate(["Tổng", "Cộng 2 tháng", "Tổng lực 11.11", "Sale", "Sale"])]
    assert campaign_labels(rows) == ["Tổng (c0)", "Cộng 2 tháng (c1)", "Tổng lực 11.11", "Sale (c3)", "Sale (c4)"]
