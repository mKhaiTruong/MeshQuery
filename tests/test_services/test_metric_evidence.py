from decimal import Decimal

import pytest

from src.agents.query_registry import METRIC_REGISTRY, Domain
from src.models.schemas import DomainResult, QueryPlan
from src.services.metric_evidence import (
    MetricEvidenceError,
    build_metric_evidence,
    build_metric_table,
    same_metric_table,
)
from src.services.metric_report import format_value, render_metric_summary, validate_metric_summary

MKT_COLUMNS = ["period", "campaign_id", "campaign_name", "channel", "ad_spend", "attributed_revenue"]
SALES_COLUMNS = ["period", "campaign_id", "reconciled_revenue"]


def make_plan(metric, scope="total", *, op="query_metric", arg_metric=None):
    domains = [domain for domain in Domain if domain in METRIC_REGISTRY[metric].domains]
    inputs = METRIC_REGISTRY[metric].inputs
    plan_metrics = [name for name in METRIC_REGISTRY if name == metric or name in inputs]
    return QueryPlan.model_validate({
        "status": "awaiting_approval",
        "revision": 1,
        "domains": domains,
        "metrics": plan_metrics,
        "operations": [
            {"op": "aggregate", "args": {"by": ["period", "campaign_id"]}},
            {"op": op, "args": {"metric": arg_metric or metric, "scope": scope}},
        ],
        "params": {"period_start": "2026-10-01", "period_end": "2026-11-01", "attribution": "linear", "currency": "VND"},
        "summary": f"Truy vấn {metric} theo chiến dịch, kỳ 2026-10.",
        "queries": [
            {
                "query_id": "q_mkt_1" if domain == Domain.MARKETING else "q_sales_1",
                "domain": domain,
                "period": "2026-10",
                "source": "postgres",
                "template_id": (
                    "mkt_spend_by_campaign" if domain == Domain.MARKETING else "sales_net_sales_by_campaign_linear"
                ),
                "template_version": 1,
                "kind": "template",
                "sql": "SELECT 1",
                "est_cost": {"rows_scanned": 0},
            }
            for domain in domains
        ],
    })


def marketing_result(rows, status="ok"):
    return DomainResult(
        query_id="q_mkt_1", domain=Domain.MARKETING, status=status, columns=MKT_COLUMNS, rows=rows, elapsed_ms=5
    )


def sales_result(rows):
    return DomainResult(
        query_id="q_sales_1", domain=Domain.SALES, status="ok", columns=SALES_COLUMNS, rows=rows, elapsed_ms=5
    )


MKT_ROWS = [
    ["2026-10", "fb_1024", "FB Q4 Retarget", "facebook", "100.10", 450],
    ["2026-10", "gg_2031", "GG Search", "google", 200, "620.5"],
]
SALES_ROWS = [["2026-10", "fb_1024", "400.25"], ["2026-10", "tt_3007", 100]]


@pytest.mark.parametrize(
    ("metric", "result", "coverage", "total", "query_id"),
    [
        ("ad_spend", marketing_result(MKT_ROWS), "marketing_campaigns", Decimal("300.10"), "q_mkt_1"),
        ("attributed_revenue", marketing_result(MKT_ROWS), "marketing_campaigns", Decimal("1070.5"), "q_mkt_1"),
        ("reconciled_revenue", sales_result(SALES_ROWS), "sales_attributed_campaigns", Decimal("500.25"), "q_sales_1"),
    ],
)
def test_total_scope_sums_column_with_decimal(metric, result, coverage, total, query_id):
    evidence = build_metric_evidence(make_plan(metric), [result])
    assert evidence.metric == metric and evidence.scope == "total" and evidence.period == "2026-10"
    assert evidence.coverage == coverage
    assert evidence.campaign_count == 2
    assert evidence.total_value == total and isinstance(evidence.total_value, Decimal)
    assert evidence.source_query_ids == (query_id,)


def test_campaign_scope_has_no_total():
    evidence = build_metric_evidence(make_plan("ad_spend", "campaign"), [marketing_result(MKT_ROWS)])
    assert evidence.scope == "campaign"
    assert evidence.campaign_count == 2
    assert evidence.total_value is None


@pytest.mark.parametrize("scope", ["total", "campaign"])
def test_empty_period_has_zero_campaigns_and_no_total(scope):
    evidence = build_metric_evidence(make_plan("ad_spend", scope), [marketing_result([])])
    assert evidence.campaign_count == 0
    assert evidence.total_value is None
    text = render_metric_summary(evidence)
    assert "Không có dữ liệu" in text
    assert validate_metric_summary(text, evidence).passed


def test_rendered_summary_validates_against_evidence():
    evidence = build_metric_evidence(make_plan("ad_spend"), [marketing_result(MKT_ROWS)])
    text = render_metric_summary(evidence)
    assert "300 VND" in text
    assert validate_metric_summary(text, evidence).passed


def test_reported_roas_is_total_attributed_over_total_spend():
    evidence = build_metric_evidence(make_plan("reported_roas"), [marketing_result(MKT_ROWS)])
    assert evidence.coverage == "marketing_campaigns"
    assert evidence.source_query_ids == ("q_mkt_1",)
    assert evidence.campaign_count == 2
    assert evidence.total_value == Decimal("3.57")  # 1070.5 / 300.10 = 3.5671...


def test_reconciled_roas_left_joins_sales_onto_marketing_campaigns():
    results = [marketing_result(MKT_ROWS), sales_result(SALES_ROWS)]
    evidence = build_metric_evidence(make_plan("reconciled_roas"), results)
    assert evidence.coverage == "marketing_left_join_sales"
    assert evidence.source_query_ids == ("q_mkt_1", "q_sales_1")
    assert evidence.campaign_count == 2
    # tt_3007 has Sales revenue but no Marketing row, so it is left out: 400.25 / 300.10 = 1.3337...
    assert evidence.total_value == Decimal("1.33")
    text = render_metric_summary(evidence)
    assert "1.33 lần" in text
    assert validate_metric_summary(text, evidence).passed


def _cumulative_plan(metric, start=(2026, 8, 1), end=(2026, 10, 1), grain="month"):
    """Build a real query_metric plan over whole months / weeks [start, end) (default 08–09/2026), one query per period and domain."""
    from datetime import date
    from unittest.mock import Mock

    from src.agents.plan_builder import QueryValidator, build_query_plan
    from src.agents.planner import AnalysisFilters, PlannerAnalysis
    from src.agents.query_registry import PlannerIntent
    from src.models.schemas import PlannerStatus

    analysis = PlannerAnalysis(
        status=PlannerStatus.READY, intent=PlannerIntent.QUERY_METRIC,
        domains=[domain for domain in Domain if domain in METRIC_REGISTRY[metric].domains], metrics=[metric],
        filters=AnalysisFilters(grain=grain, period_start=date(*start), period_end=date(*end)),
        metric_scope="total",
    )
    validator = Mock(spec=QueryValidator)
    validator.estimate_rows.return_value = 1
    return build_query_plan(analysis, validator=validator, max_rows_scanned=100).plan


def _result(query, rows):
    columns = MKT_COLUMNS if query.domain == Domain.MARKETING else SALES_COLUMNS
    return DomainResult(
        query_id=query.query_id, domain=query.domain, status="ok", columns=columns, rows=rows, elapsed_ms=1
    )


def test_cumulative_roas_is_summed_revenue_over_summed_spend():
    plan = _cumulative_plan("reconciled_roas")
    rows = {
        ("marketing", "2026-08"): [["2026-08", "fb_1", "FB", "facebook", 100, 0]],
        ("marketing", "2026-09"): [["2026-09", "fb_1", "FB", "facebook", 300, 0], ["2026-09", "gg_2", "GG", "google", 100, 0]],
        ("sales", "2026-08"): [["2026-08", "fb_1", 500]],
        ("sales", "2026-09"): [["2026-09", "fb_1", 100], ["2026-09", "gg_2", 400]],
    }
    results = [_result(query, rows[(query.domain, query.period)]) for query in plan.queries]

    evidence = build_metric_evidence(plan, results)

    # (500 + 100 + 400) / (100 + 300 + 100) = 2.00, không phải trung bình ROAS từng tháng (5.0 và 1.25).
    assert evidence.total_value == Decimal("2.00")
    assert evidence.period == "08–09/2026"
    assert evidence.campaign_count == 2
    assert len(evidence.source_query_ids) == 4
    text = render_metric_summary(evidence)
    assert "08–09/2026" in text
    assert validate_metric_summary(text, evidence).passed
    table = build_metric_table(plan, results)
    assert table.period == "08–09/2026"
    assert {row.campaign_id: row.value for row in table.rows} == {"fb_1": Decimal("1.50"), "gg_2": Decimal("4.00")}


def test_cumulative_raw_metric_sums_every_month():
    plan = _cumulative_plan("ad_spend")
    months = {"2026-08": [["2026-08", "fb_1", "FB", "facebook", "100.10", 0]], "2026-09": [["2026-09", "fb_1", "FB", "facebook", 200, 0]]}
    evidence = build_metric_evidence(plan, [_result(query, months[query.period]) for query in plan.queries])
    assert evidence.total_value == Decimal("300.10")


def test_cumulative_weeks_are_summed_and_named_as_weeks():
    plan = _cumulative_plan("ad_spend", (2026, 8, 31), (2026, 9, 21), "week")
    spend = {"2026-W36": 100, "2026-W37": 20, "2026-W38": 3}
    results = [_result(query, [[query.period, "fb_1", "FB", "facebook", spend[query.period], 0]]) for query in plan.queries]
    evidence = build_metric_evidence(plan, results)
    assert (evidence.total_value, evidence.period) == (Decimal("123"), "W36–W38/2026")
    text = render_metric_summary(evidence)
    assert "W36–W38/2026" in text and validate_metric_summary(text, evidence).passed


def test_cumulative_rows_still_checked_against_their_own_month():
    plan = _cumulative_plan("ad_spend")
    wrong = [_result(query, [["2026-08", "fb_1", "FB", "facebook", 1, 0]]) for query in plan.queries]  # tháng 9 trả dòng tháng 8
    with pytest.raises(MetricEvidenceError, match="period_mismatch"):
        build_metric_evidence(plan, wrong)


def _q3_results(plan, *, status_of=None):
    """Return one ok result per Q3/2026 query (ad_spend 100 / 200 / 300); `status_of` overrides a month's status."""
    spend = {"2026-07": 100, "2026-08": 200, "2026-09": 300}
    return [
        _result(query, [[query.period, "fb_1", "FB", "facebook", spend[query.period], 0]]).model_copy(
            update={"status": (status_of or {}).get(query.period, "ok")}
        )
        for query in plan.queries
    ]


def test_q3_span_sums_all_three_months():
    """Đối chứng cho 2 test dưới: đủ 3 tháng ok thì tổng = 100 + 200 + 300."""
    plan = _cumulative_plan("ad_spend", start=(2026, 7, 1), end=(2026, 10, 1))
    evidence = build_metric_evidence(plan, _q3_results(plan))
    assert (evidence.period, evidence.total_value) == ("Q3/2026", Decimal("600"))


def test_span_with_one_month_source_error_raises_instead_of_partial_total():
    """Kiểm tra 1 tháng trong khoảng bị source_error → raise, không trả tổng 2 tháng còn lại (300 hoặc 400)."""
    plan = _cumulative_plan("ad_spend", start=(2026, 7, 1), end=(2026, 10, 1))
    with pytest.raises(MetricEvidenceError, match="source_error"):
        build_metric_evidence(plan, _q3_results(plan, status_of={"2026-08": "source_error"}))


def test_span_with_missing_month_result_raises_instead_of_partial_total():
    """Kiểm tra thiếu kết quả query của 1 tháng → raise, không cộng âm thầm 2 tháng còn lại."""
    plan = _cumulative_plan("ad_spend", start=(2026, 7, 1), end=(2026, 10, 1))
    results = [result for result in _q3_results(plan) if result.rows[0][0] != "2026-08"]
    assert len(results) == len(plan.queries) - 1
    with pytest.raises(MetricEvidenceError, match="domain_results_mismatch"):
        build_metric_evidence(plan, results)


def test_roas_rounds_half_up_to_two_places():
    rows = [["2026-10", "fb_1", "x", "fb", 8, 1]]
    assert build_metric_evidence(make_plan("reported_roas"), [marketing_result(rows)]).total_value == Decimal("0.13")


@pytest.mark.parametrize(
    ("metric", "results"),
    [
        ("reported_roas", [marketing_result([["2026-10", "fb_1", "x", "fb", "0", 450]])]),
        ("reconciled_roas", [marketing_result([["2026-10", "fb_1", "x", "fb", 0, 0]]), sales_result([["2026-10", "fb_1", 9]])]),
    ],
)
def test_roas_with_zero_spend_has_no_total(metric, results):
    evidence = build_metric_evidence(make_plan(metric), results)
    assert evidence.campaign_count == 1
    assert evidence.total_value is None
    text = render_metric_summary(evidence)
    assert "Không xác định được giá trị tổng hợp" in text
    assert validate_metric_summary(text, evidence).passed


@pytest.mark.parametrize("metric", ["reported_roas", "reconciled_roas"])
def test_roas_campaign_scope_has_no_total(metric):
    results = [marketing_result(MKT_ROWS), sales_result(SALES_ROWS)][: len(METRIC_REGISTRY[metric].domains)]
    evidence = build_metric_evidence(make_plan(metric, "campaign"), results)
    assert evidence.campaign_count == 2 and evidence.total_value is None


def test_source_error_raises():
    with pytest.raises(MetricEvidenceError, match="source_error"):
        build_metric_evidence(make_plan("ad_spend"), [marketing_result([], status="source_error")])


@pytest.mark.parametrize(
    ("plan", "results", "message"),
    [
        (make_plan("ad_spend", arg_metric="invented_metric"), [marketing_result(MKT_ROWS)], "unsupported_metric"),
        (make_plan("reconciled_roas"), [marketing_result(MKT_ROWS)], "domain_results_mismatch"),
        (make_plan("ad_spend", op="rank_metric"), [marketing_result(MKT_ROWS)], "query_metric_operation_required"),
        (make_plan("ad_spend"), [], "domain_results_mismatch"),
        (make_plan("ad_spend"), [sales_result(SALES_ROWS)], "domain_results_mismatch"),
        (make_plan("ad_spend"), [marketing_result([["2026-10", "fb_1", "x", "fb", None, 1]])], "invalid_numeric_result"),
        (make_plan("ad_spend"), [marketing_result([["2026-10", " ", "x", "fb", 1, 1]])], "invalid_campaign_id"),
    ],
)
def test_invalid_inputs_raise(plan, results, message):
    with pytest.raises(MetricEvidenceError, match=message):
        build_metric_evidence(plan, results)


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        # A September row inside an October plan must not be reported as October.
        ([["2026-09", "fb_1", "x", "fb", 100, 200]], "period_mismatch"),
        # Spend 100 repeated for the same (period, campaign_id) would sum to 200.
        ([["2026-10", "fb_1", "x", "fb", 100, 200], ["2026-10", "fb_1", "x", "fb", 100, 200]], "duplicate_row"),
        # Spend -100 with revenue 200 would give ROAS -2.00.
        ([["2026-10", "fb_1", "x", "fb", -100, 200]], "negative_spend"),
    ],
    ids=["september_row", "repeated_spend_100", "spend_minus_100"],
)
def test_rows_rejected_like_reconciliation_engine(rows, message):
    with pytest.raises(MetricEvidenceError, match=message):
        build_metric_evidence(make_plan("reported_roas"), [marketing_result(rows)])


# ----- MetricTable: 1 dòng / campaign, cùng luật với phần tính tổng -----


def _table(table):
    return [(row.campaign_id, row.campaign_name, row.channel, row.value) for row in table.rows]


@pytest.mark.parametrize("scope", ["total", "campaign"])
def test_table_lists_raw_metric_per_campaign_whatever_the_scope(scope):
    plan, results = make_plan("ad_spend", scope), [marketing_result(MKT_ROWS)]
    table = build_metric_table(plan, results)
    assert (table.metric, table.period, table.unit) == ("ad_spend", "2026-10", "VND")
    assert _table(table) == [
        ("fb_1024", "FB Q4 Retarget", "facebook", Decimal("100.10")),
        ("gg_2031", "GG Search", "google", Decimal("200")),
    ]


@pytest.mark.parametrize(
    ("metric", "results"),
    [
        ("ad_spend", [marketing_result(MKT_ROWS)]),
        ("attributed_revenue", [marketing_result(MKT_ROWS)]),
        ("reconciled_revenue", [sales_result(SALES_ROWS)]),
    ],
)
def test_table_sum_equals_total_for_raw_metrics(metric, results):
    """Kiểm tra Σ value của bảng = total_value: bảng và lời tóm tắt đọc cùng 1 tập dòng, cùng Decimal."""
    plan = make_plan(metric)
    table = build_metric_table(plan, results)
    assert sum(row.value for row in table.rows) == build_metric_evidence(plan, results).total_value


@pytest.mark.parametrize("metric", ["ad_spend", "reported_roas", "reconciled_roas"])
def test_table_total_is_the_number_in_the_summary(metric):
    """Số to ở Overview = số trong lời; ROAS chung không cộng ra được từ các dòng nên bảng phải mang theo."""
    results = [marketing_result(MKT_ROWS), *([sales_result(SALES_ROWS)] if metric == "reconciled_roas" else [])]
    table = build_metric_table(make_plan(metric), results)
    assert table.total == build_metric_evidence(make_plan(metric), results).total_value is not None
    assert build_metric_table(make_plan(metric, "campaign"), results).total is None


def test_a_table_saved_before_totals_existed_still_matches():
    fresh = build_metric_table(make_plan("reported_roas"), [marketing_result(MKT_ROWS)])
    old = fresh.model_copy(update={"total": None})
    assert same_metric_table(old, fresh) and same_metric_table(fresh, fresh) and same_metric_table(None, None)
    assert not same_metric_table(fresh.model_copy(update={"total": fresh.total + 1}), fresh)
    assert not same_metric_table(old.model_copy(update={"rows": old.rows[:1]}), fresh)
    assert not same_metric_table(fresh, old) and not same_metric_table(None, fresh)


def test_table_reported_roas_is_per_campaign_and_rounded():
    table = build_metric_table(make_plan("reported_roas"), [marketing_result(MKT_ROWS)])
    assert table.unit == "ratio"
    # 450 / 100.10 = 4.4955 → 4.50; 620.5 / 200 = 3.1025 → 3.10
    assert [(row.campaign_id, row.value) for row in table.rows] == [("fb_1024", Decimal("4.50")), ("gg_2031", Decimal("3.10"))]


def test_table_reconciled_roas_left_joins_sales_per_campaign():
    table = build_metric_table(make_plan("reconciled_roas"), [marketing_result(MKT_ROWS), sales_result(SALES_ROWS)])
    # fb_1024: 400.25 / 100.10 → 4.00; gg_2031 không có dòng Sales → 0 / 200 = 0.00; tt_3007 chỉ có ở Sales → bỏ.
    assert _table(table) == [
        ("fb_1024", "FB Q4 Retarget", "facebook", Decimal("4.00")),
        ("gg_2031", "GG Search", "google", Decimal("0.00")),
    ]


def test_table_sales_only_metric_has_no_marketing_labels():
    table = build_metric_table(make_plan("reconciled_revenue"), [sales_result(SALES_ROWS)])
    assert _table(table) == [("fb_1024", None, None, Decimal("400.25")), ("tt_3007", None, None, Decimal("100"))]


def test_table_roas_with_zero_spend_has_no_value():
    rows = [["2026-10", "fb_1", "x", "fb", "0", 450], ["2026-10", "gg_1", "y", "google", 8, 1]]
    table = build_metric_table(make_plan("reported_roas"), [marketing_result(rows)])
    assert [(row.campaign_id, row.value) for row in table.rows] == [("fb_1", None), ("gg_1", Decimal("0.13"))]


def test_table_empty_period_has_no_rows():
    assert build_metric_table(make_plan("ad_spend"), [marketing_result([])]).rows == []


def test_table_json_keeps_decimal_as_string():
    """Kiểm tra JSON trả FE giữ Decimal dạng chuỗi (không mất chữ số như float), value null khi spend = 0."""
    rows = [["2026-10", "fb_1", "x", "fb", "100.10", 450], ["2026-10", "gg_1", "y", "google", 0, 1]]
    data = build_metric_table(make_plan("reported_roas"), [marketing_result(rows)]).model_dump(mode="json")
    assert data["rows"] == [
        {"campaign_id": "fb_1", "campaign_name": "x", "channel": "fb", "value": "4.50"},
        {"campaign_id": "gg_1", "campaign_name": "y", "channel": "google", "value": None},
    ]


@pytest.mark.parametrize(
    ("rows", "message"),
    [
        ([["2026-09", "fb_1", "x", "fb", 100, 200]], "period_mismatch"),
        ([["2026-10", "fb_1", "x", "fb", -100, 200]], "negative_spend"),
    ],
)
def test_table_rejects_same_rows_as_evidence(rows, message):
    with pytest.raises(MetricEvidenceError, match=message):
        build_metric_table(make_plan("ad_spend"), [marketing_result(rows)])


@pytest.mark.parametrize(
    ("value", "unit", "expected"),
    [
        ("400000000.00", "VND", "400.000.000"),  # tiền: nhóm nghìn bằng ".", bỏ ",00"
        ("1000", "VND", "1.000"),
        ("999", "VND", "999"),
        ("0.00", "VND", "0"),
        ("1234.50", "VND", "1.235"),  # VND không có xu: đơn chia 3 chiến dịch từng ra "37.703.218,91634585 VND"
        ("-0.40", "VND", "0"),
        ("-1500000", "VND", "-1.500.000"),
        ("2.50", "lần", "2.50"),  # ROAS / tỷ lệ giữ nguyên format cũ
        ("1234.5", "lần", "1234.5"),
    ],
)
def test_format_value_groups_only_vnd_amounts(value, unit, expected):
    assert format_value(Decimal(value), unit) == expected


def test_a_number_the_manager_typed_keeps_its_decimals():
    assert format_value(Decimal("1234.50"), "VND", exact=True) == "1.234,5"


def test_large_vnd_total_renders_grouped_and_still_validates():
    # Tổng tiền lớn hiển thị "400.000.000 VND"; validator Gate 2 chấp nhận đúng bản đó, chặn format cũ.
    rows = [["2026-10", "fb_1", "Facebook A", "facebook", "250000000.00", "0"],
            ["2026-10", "gg_1", "Google B", "google", "150000000.00", "0"]]
    evidence = build_metric_evidence(make_plan("ad_spend"), [marketing_result(rows)])

    text = render_metric_summary(evidence)

    assert text.endswith("Giá trị tổng hợp là 400.000.000 VND.")
    assert validate_metric_summary(text, evidence).passed
    assert not validate_metric_summary(text.replace("400.000.000", "400000000.00"), evidence).passed


@pytest.mark.parametrize(("change", "words", "result"), [
    ({"op": "subtract", "amount": "50", "note": "dự phòng"}, "Trừ 50 VND do Manager đưa vào (dự phòng), còn {} VND.", -50),
    ({"op": "add", "amount": "50"}, "Cộng 50 VND do Manager đưa vào, thành {} VND.", 50),
    ({"op": "subtract", "amount": "5000"}, "Trừ 5.000 VND do Manager đưa vào, còn {} VND.", -5000),  # âm vẫn nói đúng số
])
def test_manager_amount_is_applied_after_the_total_and_named_as_theirs(change, words, result):
    plan, results = make_plan("ad_spend"), [marketing_result(MKT_ROWS)]
    plain = build_metric_table(plan, results)
    plan.operations[-1].args["adjustment"] = change
    table, evidence = build_metric_table(plan, results), build_metric_evidence(plan, results)

    assert (table.rows, table.total) == (plain.rows, plain.total)  # số từ dữ liệu không đổi
    assert table.adjustment.result == plain.total + result == evidence.adjustment.result
    summary = render_metric_summary(evidence)
    assert summary.endswith(words.format(format_value(table.adjustment.result, "VND")))
    assert validate_metric_summary(summary, evidence).passed
    assert not validate_metric_summary(summary.replace("do Manager đưa vào", ""), evidence).passed  # Gate 2 khoá lời
    assert not same_metric_table(plain, table)


def test_manager_amount_on_no_data_or_on_roas():
    empty, roas = make_plan("ad_spend"), make_plan("reported_roas")
    for plan in (empty, roas):
        plan.operations[-1].args["adjustment"] = {"op": "subtract", "amount": "50"}
    assert build_metric_table(empty, [marketing_result([])]).adjustment is None
    assert render_metric_summary(build_metric_evidence(empty, [marketing_result([])])).endswith("Không có dữ liệu.")
    with pytest.raises(MetricEvidenceError, match="invalid_adjustment"):
        build_metric_table(roas, [marketing_result(MKT_ROWS)])
