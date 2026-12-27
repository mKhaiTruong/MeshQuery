"""build_trend_table (campaign × kỳ, mỗi kỳ cùng luật metric_table) và writer tất định của trend_analysis."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from src.agents.query_registry import METRIC_REGISTRY, Domain
from src.models.schemas import DomainResult, QueryPlan, TrendTable
from src.services.metric_evidence import MetricEvidenceError, build_trend_table
from src.services.report_artifact_validation import validate_artifacts
from src.services.report_builder_adapter import ReportBuilderAdapter
from src.services.ticket_adapters import _ground_edited_summary
from src.services.trend_report import render_trend_summary, validate_trend_summary
from tests.test_services.test_metric_evidence import MKT_COLUMNS, SALES_COLUMNS

PERIODS = ("2026-08", "2026-09", "2026-10")


def trend_plan(metric, periods=PERIODS, *, arg_periods=None):
    """Plan trend thật (qua validator QueryPlan): 1 query / domain / kỳ, query_id q_mkt_<i> / q_sales_<i>."""
    domains = [domain for domain in Domain if domain in METRIC_REGISTRY[metric].domains]
    inputs = METRIC_REGISTRY[metric].inputs
    return QueryPlan.model_validate({
        "status": "awaiting_approval",
        "revision": 1,
        "domains": domains,
        "metrics": [name for name in METRIC_REGISTRY if name == metric or name in inputs],
        "operations": [
            {"op": "aggregate", "args": {"by": ["period", "campaign_id"]}},
            {"op": "trend_analysis", "args": {"metric": metric, "periods": list(arg_periods or periods)}},
        ],
        "params": {"period_start": "2026-08-01", "period_end": "2026-11-01", "attribution": "linear", "currency": "VND"},
        "summary": f"Chuỗi {metric}",
        "queries": [
            {
                "query_id": f"{'q_mkt' if domain == Domain.MARKETING else 'q_sales'}_{index}",
                "domain": domain,
                "period": period,
                "source": "postgres",
                "template_id": "mkt_spend_by_campaign" if domain == Domain.MARKETING else "sales_net_sales_by_campaign_linear",
                "template_version": 1,
                "kind": "template",
                "sql": "SELECT 1",
                "est_cost": {"rows_scanned": 0},
            }
            for index, period in enumerate(periods, 1)
            for domain in domains
        ],
    })


def mkt(index, period, rows):
    """Marketing result của kỳ thứ `index`; rows = [(campaign_id, name, spend, attributed_revenue)]."""
    return DomainResult(
        query_id=f"q_mkt_{index}", domain=Domain.MARKETING, status="ok", columns=MKT_COLUMNS, elapsed_ms=1,
        rows=[[period, campaign_id, name, "facebook", spend, revenue] for campaign_id, name, spend, revenue in rows],
    )


def sales(index, period, rows):
    """Sales result của kỳ thứ `index`; rows = [(campaign_id, reconciled_revenue)]."""
    return DomainResult(
        query_id=f"q_sales_{index}", domain=Domain.SALES, status="ok", columns=SALES_COLUMNS, elapsed_ms=1,
        rows=[[period, campaign_id, revenue] for campaign_id, revenue in rows],
    )


# fb_1 có ở 08, 09 (không có ở 10); gg_1 có ở 09, 10. Tên fb_1 đổi ở 09.
SPEND = [
    mkt(1, "2026-08", [("fb_1", "FB A", 100, 0)]),
    mkt(2, "2026-09", [("fb_1", "FB A mới", 120, 0), ("gg_1", "GG B", 80, 0)]),
    mkt(3, "2026-10", [("gg_1", "GG B", 90, 0)]),
]


def _rows(table):
    return [(row.campaign_id, row.campaign_name, row.values) for row in table.rows]


def with_last_op(plan, op):
    """Thay op cuối sau khi validate (schema đã chặn plan nhiều kỳ với op khác, ở đây chỉ để thử evidence)."""
    operations = [*plan.operations[:-1], plan.operations[-1].model_copy(update={"op": op})]
    return plan.model_copy(update={"operations": operations})


# ----- build_trend_table -----


def test_raw_metric_series_and_totals_per_period():
    table = build_trend_table(trend_plan("ad_spend"), SPEND)
    assert (table.metric, table.unit, table.periods) == ("ad_spend", "VND", list(PERIODS))
    # Không có dòng ở kỳ đó → None; tên lấy kỳ mới nhất có tên.
    assert _rows(table) == [
        ("fb_1", "FB A mới", [Decimal("100"), Decimal("120"), None]),
        ("gg_1", "GG B", [None, Decimal("80"), Decimal("90")]),
    ]
    assert table.totals == [Decimal("100"), Decimal("200"), Decimal("90")]


def test_reconciled_roas_uses_metric_table_rules_each_period():
    results = [
        # 08: fb_1 250 / 100 = 2.50; gg_1 không có Sales → 0 / 50 = 0.00; tt_9 chỉ ở Sales → bỏ.
        mkt(1, "2026-08", [("fb_1", "FB A", 100, 0), ("gg_1", "GG B", 50, 0)]),
        sales(1, "2026-08", [("fb_1", 250), ("tt_9", 999)]),
        # 09: fb_1 spend 0 → ROAS None; gg_1 50 / 100 = 0.50; tổng (30 + 50) / 100 = 0.80.
        mkt(2, "2026-09", [("fb_1", "FB A", 0, 0), ("gg_1", "GG B", 100, 0)]),
        sales(2, "2026-09", [("fb_1", 30), ("gg_1", 50)]),
        # 10: kỳ rỗng.
        mkt(3, "2026-10", []),
        sales(3, "2026-10", []),
    ]
    table = build_trend_table(trend_plan("reconciled_roas"), results)
    assert table.unit == "ratio"
    assert _rows(table) == [
        ("fb_1", "FB A", [Decimal("2.50"), None, None]),
        ("gg_1", "GG B", [Decimal("0.00"), Decimal("0.50"), None]),
    ]
    # 08: (250 + 0) / 150 = 1.666… → 1.67 (tt_9 không tính).
    assert table.totals == [Decimal("1.67"), Decimal("0.80"), None]


def test_sales_only_metric_has_no_marketing_labels():
    results = [sales(1, "2026-08", [("fb_1", 10)]), sales(2, "2026-09", []), sales(3, "2026-10", [("fb_1", 30)])]
    table = build_trend_table(trend_plan("reconciled_revenue"), results)
    assert _rows(table) == [("fb_1", None, [Decimal("10"), None, Decimal("30")])]
    assert table.totals == [Decimal("10"), None, Decimal("30")]


@pytest.mark.parametrize(
    ("plan", "results", "message"),
    [
        (with_last_op(trend_plan("ad_spend"), "filter_metric"), SPEND, "trend_analysis_operation_required"),
        (trend_plan("ad_spend", arg_periods=["2026-09", "2026-08", "2026-10"]), SPEND, "invalid_trend_args"),
        (trend_plan("ad_spend", arg_periods=["2026-08", "2026-09"]), SPEND, "invalid_trend_args"),
        (trend_plan("ad_spend"), SPEND[:2], "domain_results_mismatch"),
        # Dòng tháng 9 nằm trong kết quả của query tháng 8.
        (trend_plan("ad_spend"), [mkt(1, "2026-09", [("fb_1", "x", 1, 0)]), *SPEND[1:]], "period_mismatch"),
    ],
    ids=["wrong_op", "periods_not_ascending", "periods_not_matching_queries", "missing_result", "row_off_period"],
)
def test_invalid_trend_inputs_raise(plan, results, message):
    with pytest.raises(MetricEvidenceError, match=message):
        build_trend_table(plan, results)


def test_trend_table_rejects_rows_of_wrong_width():
    with pytest.raises(ValidationError, match="đúng 1 giá trị cho mỗi kỳ"):
        TrendTable(metric="ad_spend", unit="VND", periods=["2026-08", "2026-09"], totals=[None, None],
                   rows=[{"campaign_id": "fb_1", "values": [Decimal("1")]}])


# ----- render / validate -----


def test_render_lists_series_in_period_order_and_says_why_a_value_is_missing():
    text = render_trend_summary(build_trend_table(trend_plan("ad_spend"), SPEND), add_up=True, left_out=None)
    assert text == (
        "Chi phí quảng cáo các kỳ 2026-08 → 2026-09 → 2026-10:\n"
        "- Tổng: 100 → 200 → 90 VND\n"
        "- Cộng 3 tháng: 390 VND\n"
        "- FB A mới: 100 → 120 VND → không chạy\n"
        "- GG B: không chạy → 80 → 90 VND"
    )
    # Chỉ liệt kê số, không nhận xét xu hướng.
    assert not any(word in text.lower() for word in ("tăng", "giảm", "xu hướng"))


def test_a_long_trend_names_the_period_next_to_each_value():
    """12 tuần mà chỉ 2 tuần có chi: trước đây là "không chạy → không chạy → …" phải đếm mới biết tuần nào."""
    weeks = [f"2026-W{week}" for week in range(37, 49)]
    row = [None] * 4 + [Decimal("400"), None, None, None, Decimal("450"), None, None, None]
    table = TrendTable(metric="ad_spend", unit="VND", periods=weeks, totals=row, rows=[
        {"campaign_id": "gg", "campaign_name": "GG", "values": row}, {"campaign_id": "fb", "campaign_name": "FB", "values": [Decimal(week) for week in range(1, 13)]},
    ])
    header, total, added, gg, fb = render_trend_summary(table, add_up=True, left_out=None).split("\n")
    assert header == "Chi phí quảng cáo các kỳ 2026-W37 đến 2026-W48:"
    assert total == "- Tổng: 2026-W41: 400 → 2026-W45: 450 VND; các kỳ khác không có số liệu"
    assert added == "- Cộng 12 tuần: 850 VND"
    assert gg == "- GG: 2026-W41: 400 → 2026-W45: 450 VND; các kỳ khác không chạy"
    assert fb.startswith("- FB: 2026-W37: 1 → 2026-W38: 2 → ") and fb.endswith("2026-W48: 12 VND")
    assert validate_trend_summary("\n".join([header, total, added, gg, fb]), table, add_up=True, left_out=None).passed


def test_the_whole_range_is_added_up_only_where_a_sum_means_something():
    """Khuê 2026-12-27: "chi phí từ t8 -> t11" = từng tháng + tổng. ROAS không cộng được; so sánh 2 kỳ thì không cần."""
    def text(metric, unit, totals, add_up=True, left_out=None):
        periods = [f"2026-{month:02d}" for month in range(8, 8 + len(totals))]
        rows = [{"campaign_id": "a", "values": totals}]
        return render_trend_summary(TrendTable(metric=metric, unit=unit, periods=periods, totals=totals, rows=rows), add_up=add_up, left_out=left_out)

    assert "- Cộng 2 tháng: 300 VND" in text("ad_spend", "VND", [Decimal(100), Decimal(200)])
    assert "- Cộng 3 tháng: 300 VND" in text("ad_spend", "VND", [Decimal(100), None, Decimal(200)])
    for silent in (text("reported_roas", "ratio", [Decimal(1), Decimal(2)]), text("ad_spend", "VND", [None, None]), text("ad_spend", "VND", [Decimal(5)]),
                   text("ad_spend", "VND", [Decimal(100), Decimal(200)], add_up=False, left_out=None)):
        assert "Cộng" not in silent


def test_render_empty_trend():
    results = [mkt(1, "2026-08", []), mkt(2, "2026-09", []), mkt(3, "2026-10", [])]
    text = render_trend_summary(build_trend_table(trend_plan("ad_spend"), results), add_up=True, left_out=None)
    assert text == "Chi phí quảng cáo các kỳ 2026-08 → 2026-09 → 2026-10: không có dữ liệu."


def test_validate_accepts_exact_render_and_rejects_changed_value_or_dash():
    table = build_trend_table(trend_plan("ad_spend"), SPEND)
    text = render_trend_summary(table, add_up=True, left_out=None)
    assert validate_trend_summary(f"\n{text}\n", table, add_up=True, left_out=None).passed
    wrong = validate_trend_summary(text.replace("120", "130"), table, add_up=True, left_out=None)
    assert (wrong.passed, wrong.code) == (False, "unsupported_claim")
    # Điền số vào chỗ "không chạy" (bịa giá trị cho kỳ không có dữ liệu) cũng bị chặn.
    assert not validate_trend_summary(text.replace("120 VND → không chạy", "120 → 0 VND"), table, add_up=True, left_out=None).passed


# ----- so sánh 2 kỳ trên 1 nguồn = xu hướng 2 kỳ -----


def compare_plan(metric, *, base="2026-10", target="2026-11"):
    """Plan compare_period 1 domain, qua validator QueryPlan."""
    plan = trend_plan(metric).model_dump(mode="json")
    plan["operations"][-1] = {"op": "compare_period", "args": {"base": base, "target": target, "metrics": [metric]}}
    plan["params"] |= {"period_start": "2026-11-01", "period_end": "2026-12-01",
                       "compare_start": "2026-10-01", "compare_end": "2026-11-01"}
    plan["queries"] = [{**plan["queries"][0], "query_id": f"q_mkt_{i}", "period": p} for i, p in enumerate((target, base), 1)]
    return QueryPlan.model_validate(plan)


def test_single_source_comparison_reports_the_metric_of_both_periods():
    """Từng chỉ in "Đã chạy 2 truy vấn… chưa tính Reported / Reconciled ROAS", không có số nào."""
    plan = compare_plan("reported_roas")
    results = [
        mkt(1, "2026-11", [("fb_1", "FB A", 100, 700)]),
        mkt(2, "2026-10", [("fb_1", "FB A", 100, 500), ("gg_1", "GG B", 0, 0)]),
    ]
    draft = ReportBuilderAdapter(lambda *_: pytest.fail("không có gì để đối soát")).build(plan, results)
    table = draft.evidence.trend_table
    assert (table.metric, table.periods, table.totals) == ("reported_roas", ["2026-10", "2026-11"], [Decimal("5.00"), Decimal("7.00")])
    assert _rows(table) == [("fb_1", "FB A", [Decimal("5.00"), Decimal("7.00")]), ("gg_1", "GG B", [None, None])]
    assert draft.summary_text == render_trend_summary(table, add_up=True, left_out=None)
    # Gate 2: đúng lời đã sinh thì qua, sửa số thì chặn.
    assert validate_artifacts(plan, draft.evidence).passed
    assert _ground_edited_summary(draft.summary_text, draft, plan).passed
    assert not _ground_edited_summary(draft.summary_text.replace("7", "9"), draft, plan).passed
