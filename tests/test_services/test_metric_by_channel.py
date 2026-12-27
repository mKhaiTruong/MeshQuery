"""Báo cáo "từng kênh": cộng các dòng campaign đã duyệt theo kênh, không thêm SQL nào."""

from decimal import Decimal

import pytest

from src.services.chart_rules import allowed_charts
from src.services.metric_evidence import MetricEvidenceError, build_metric_evidence, build_metric_table
from src.services.metric_report import render_metric_summary, validate_metric_summary
from tests.test_services.test_chart_rules import evidence
from tests.test_services.test_metric_evidence import make_plan, marketing_result, sales_result

MKT = [
    ["2026-10", "fb_1", "FB A", "facebook", 100, 450], ["2026-10", "fb_2", "FB B", "facebook", 300, 150],
    ["2026-10", "gg_1", "GG A", "google", 200, 500], ["2026-10", "em_1", "EM A", "email", 0, 90],
]
# tt_9 không có bên Marketing: không thuộc kênh nào, đứng ngoài như ở bảng từng campaign.
SALES = [["2026-10", "fb_1", 200], ["2026-10", "fb_2", 200], ["2026-10", "gg_1", 500], ["2026-10", "tt_9", 999]]


def results(metric):
    return [marketing_result(MKT), sales_result(SALES)] if metric == "reconciled_roas" else [marketing_result(MKT)]


@pytest.mark.parametrize(("metric", "rows", "total", "said"), [
    ("ad_spend", {"email": 0, "facebook": 400, "google": 200}, "600", "Từng kênh: Facebook 400 VND, Google 200 VND, Email 0 VND. Tổng 600 VND."),
    ("attributed_revenue", {"email": 90, "facebook": 600, "google": 500}, "1190",
     "Từng kênh: Facebook 600 VND, Google 500 VND, Email 90 VND. Tổng 1.190 VND."),
    # ROAS của kênh = Σ doanh thu / Σ chi phí của kênh, không phải trung bình ROAS các campaign.
    ("reported_roas", {"email": None, "facebook": "1.50", "google": "2.50"}, "1.98", None),
    ("reconciled_roas", {"email": None, "facebook": "1.00", "google": "2.50"}, "1.50", None),
])
def test_one_row_per_channel_and_the_same_total(metric, rows, total, said):
    plan = make_plan(metric, "channel")
    table = build_metric_table(plan, results(metric))
    assert table.group == "channel"
    assert {row.campaign_id: row.value for row in table.rows} == {k: None if v is None else Decimal(str(v)) for k, v in rows.items()}
    assert table.total == Decimal(total) == build_metric_table(make_plan(metric, "total"), results(metric)).total
    evidence = build_metric_evidence(plan, results(metric))
    summary = render_metric_summary(evidence)
    assert validate_metric_summary(summary, evidence).passed
    assert said is None or summary.endswith(said)
    if metric.endswith("roas"):
        assert "Email không chi tiền" in summary and "Chung" in summary and "Tổng" not in summary


def test_sales_alone_has_no_channel():
    with pytest.raises(MetricEvidenceError, match="channel_scope_requires_marketing"):
        build_metric_table(make_plan("reconciled_revenue", "channel"), [sales_result(SALES)])


def test_charts_are_the_ones_the_web_draws_for_a_channel_table():
    def ids(metric):
        table = build_metric_table(make_plan(metric, "channel"), results(metric))
        return [chart.id for chart in allowed_charts(evidence(metric_table=table))]

    assert ids("ad_spend") == ["metric:kpi", "ad_spend_by_channel:hbar", "ad_spend_by_channel:donut", "detail:table"]
    assert ids("reconciled_roas") == ["metric:kpi", "reconciled_roas_by_channel:hbar", "detail:table"]
