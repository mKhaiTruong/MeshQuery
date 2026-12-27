"""Báo cáo "từng kênh": cộng các dòng campaign đã duyệt theo kênh, không thêm SQL nào."""

from decimal import Decimal

import pytest

from src.models.schemas import OperationType
from src.services.chart_rules import allowed_charts
from src.services.filter_report import render_filter_summary
from src.services.metric_evidence import (
    MetricEvidenceError,
    build_filter_table,
    build_metric_evidence,
    build_metric_table,
    build_rank_table,
    build_trend_table,
    metric_operation,
)
from src.services.metric_report import render_metric_summary, validate_metric_summary
from src.services.rank_report import render_rank_summary
from src.services.trend_report import render_trend_summary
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


def op_plan(op, metric="ad_spend", **args):
    plan = make_plan(metric)
    operation = plan.operations[-1].model_copy(update={"op": OperationType(op), "args": {"metric": metric, "scope": "channel", **args}})
    return plan.model_copy(update={"operations": [*plan.operations[:-1], operation]})


def test_ranked_channels_keep_ties_in_sight_and_carry_no_total():
    table = build_rank_table(op_plan("rank_metric", limit=4, direction="desc"), results("ad_spend"))
    assert [(row.campaign_name, row.value) for row in table.rows] == [("Facebook", 400), ("Google", 200), ("Email", 0)]
    assert (table.group, table.total) == ("channel", None)
    assert render_rank_summary(table, limit=4, direction="desc") == (
        "Chi phí quảng cáo kỳ 2026-10, các kênh từ cao xuống thấp:\n1. Facebook: 400 VND\n2. Google: 200 VND\n3. Email: 0 VND"
    )
    top = build_rank_table(op_plan("rank_metric", limit=2, direction="asc"), results("ad_spend"))
    assert render_rank_summary(top, limit=2, direction="asc").startswith("Chi phí quảng cáo kỳ 2026-10, 2 kênh thấp nhất:\n1. Email")


def test_filtered_channels():
    plan = op_plan("filter_metric", operator="gt", value="200", unit="VND")
    table = build_filter_table(plan, results("ad_spend"))
    said = render_filter_summary(table, operator="gt", threshold=Decimal(200))
    assert [row.campaign_id for row in table.rows] == ["facebook"]  # từng chiến dịch thì FB B (300) mới đạt; cộng theo kênh là 400
    assert ", 1 kênh có giá trị" in said and said.endswith("- Facebook: 400 VND")


@pytest.mark.parametrize("metric", ["ad_spend", "reconciled_roas"])
def test_two_months_per_channel_read_as_a_two_period_table(metric):
    """ROAS đối soát cần 2 nguồn: từng chiến dịch thì đi đường UC03, theo kênh thì cùng bảng 2 kỳ với chỉ số 1 nguồn."""
    plan, loaded = make_plan(metric), []
    queries = []
    for month, factor in (("2026-09", 2), ("2026-10", 1)):
        for query in plan.queries:
            query_id = f"{query.query_id}_{month}"
            queries.append(query.model_copy(update={"query_id": query_id, "period": month}))
            source = marketing_result(MKT) if query.domain == "marketing" else sales_result(SALES)
            rows = [[month, *(cell * factor if name in {"ad_spend"} else cell for name, cell in zip(source.columns[1:], row[1:]))] for row in source.rows]
            loaded.append(source.model_copy(update={"query_id": query_id, "rows": rows}))
    compare = plan.operations[-1].model_copy(update={
        "op": OperationType.COMPARE_PERIOD, "args": {"base": "2026-09", "target": "2026-10", "metrics": [metric], "scope": "channel"},
    })
    plan = plan.model_copy(update={"queries": queries, "operations": [*plan.operations[:-1], compare]})
    assert metric_operation(plan).args == {"metric": metric, "periods": ["2026-09", "2026-10"], "scope": "channel"}
    table = build_trend_table(plan, loaded)
    facebook = next(row for row in table.rows if row.campaign_id == "facebook")
    assert table.group == "channel" and [row.campaign_id for row in table.rows] == ["email", "facebook", "google"]
    assert facebook.values == ([800, 400] if metric == "ad_spend" else [Decimal("0.50"), Decimal("1.00")])
    assert "- Facebook: " in render_trend_summary(table, add_up=True, left_out=None)
