from datetime import date
from pathlib import Path
from unittest.mock import Mock

import pytest

from src.agents.plan_builder import PlanBuildError, QueryValidator, WriteNotAllowedError, build_query_plan
from src.agents.planner import AnalysisFilters, PlannerAnalysis
from src.agents.query_registry import METRIC_REGISTRY, Domain, PlannerIntent
from src.agents.template_selector import DEFAULT_MANIFEST, ROOT, TemplateError, TemplateSelector
from src.models.manager_amount import ManagerAmount
from src.models.schemas import PlannerStatus, QueryPlan


@pytest.fixture
def validator():
    guard = Mock(spec=QueryValidator)
    guard.estimate_rows.return_value = 50
    return guard


def uc03(**filters):
    values = {"period_start": date(2026, 10, 1), "period_end": date(2026, 11, 1)}
    return PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=PlannerIntent.ROAS_GAP,
        domains=[Domain.MARKETING, Domain.SALES],
        metrics=["reported_roas", "reconciled_roas"],
        filters=AnalysisFilters(**(values | filters)),
    )


def test_uc03_selects_two_templates_and_binds_exclusive_end(validator):
    channel = "O'Reilly"
    result = build_query_plan(uc03(channels=[channel]), validator=validator, max_rows_scanned=50)
    assert result.status == "ready"
    plan = result.plan
    assert plan.status == "awaiting_approval"
    assert QueryPlan.model_validate(plan.model_dump(mode="json")) == plan
    assert plan.params.low_ratio == 0.7
    assert [operation.op for operation in plan.operations] == ["aggregate", "join", "ratio", "ratio", "flag_roas_gap"]
    assert len(plan.queries) == 2
    marketing, sales = plan.queries
    assert [query.domain for query in plan.queries] == ["marketing", "sales"]
    for query, template_id in zip(
        plan.queries, ["mkt_spend_by_campaign", "sales_net_sales_by_campaign_linear"], strict=True
    ):
        assert query.template_id == template_id
        assert query.template_version == 1
        assert query.kind == "template"
        assert query.sql == (ROOT / f"golden/sql/{template_id}.sql").read_text(encoding="utf-8").strip()
        assert query.period == "2026-10"
        assert "< :period_end" in query.sql
        assert channel not in query.sql
        assert query.est_cost.rows_scanned == 50
    window = {"grain": "month", "period_start": date(2026, 10, 1), "period_end": date(2026, 11, 1)}
    assert result.bindings == {
        "q_mkt_1": window | {"channels": [channel], "exclude_channels": None},
        "q_sales_1": window | {"as_of_date": date(2026, 12, 5)},
    }
    assert [call[0] for call in validator.mock_calls] == [
        "validate_sql", "validate_sql", "estimate_rows", "estimate_rows"
    ]
    validator.estimate_rows.assert_any_call(marketing.domain, marketing.sql, result.bindings["q_mkt_1"])
    validator.estimate_rows.assert_any_call(sales.domain, sales.sql, result.bindings["q_sales_1"])


@pytest.mark.parametrize("status", [PlannerStatus.NEEDS_CLARIFICATION, PlannerStatus.UNSUPPORTED])
def test_non_ready_never_builds_or_validates(status, validator):
    suggestions = ["Tháng 10/2026"] if status == "needs_clarification" else []
    result = build_query_plan(
        PlannerAnalysis(status=status, suggestions=suggestions), validator=validator, max_rows_scanned=100
    )
    assert result.status == result.error.code == status
    assert result.plan is None
    assert result.bindings == {}
    assert validator.mock_calls == []
    if suggestions:
        assert result.error.suggestions == suggestions


@pytest.mark.parametrize(
    ("metric", "domains", "query_ids"),
    [
        ("reconciled_roas", [Domain.MARKETING, Domain.SALES], {"q_mkt_1", "q_mkt_2", "q_sales_1", "q_sales_2"}),
        ("reported_roas", [Domain.MARKETING], {"q_mkt_1", "q_mkt_2"}),
        ("reconciled_revenue", [Domain.SALES], {"q_sales_1", "q_sales_2"}),
    ],
)
def test_compare_period_reuses_template_per_domain_and_week(validator, metric, domains, query_ids):
    analysis = PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=PlannerIntent.COMPARE_PERIOD,
        domains=domains,
        metrics=[metric],
        filters=AnalysisFilters(
            grain="week",
            period_start=date(2025, 12, 29),
            period_end=date(2026, 1, 5),
            compare_start=date(2025, 12, 22),
            compare_end=date(2025, 12, 29),
        ),
    )
    result = build_query_plan(analysis, validator=validator, max_rows_scanned=100, revision=2)
    assert result.status == PlannerStatus.READY and result.proposal is None
    assert result.plan.domains == domains
    assert validator.validate_sql.call_count == len(domains)
    assert validator.estimate_rows.call_count == len(query_ids)
    assert result.plan.revision == 2
    assert set(result.bindings) == query_ids
    assert len(result.plan.queries) == len(query_ids)
    assert result.plan.params.low_ratio is None
    operation = result.plan.operations[-1]
    assert operation.op == "compare_period"
    assert operation.args == {"base": "2025-W52", "target": "2026-W01", "metrics": [metric]}
    for query in result.plan.queries:
        assert query.kind == "template"
        expected_template = (
            "mkt_spend_by_campaign" if query.domain == Domain.MARKETING else "sales_net_sales_by_campaign_linear"
        )
        assert (query.template_id, query.template_version) == (expected_template, 1)
        assert query.period == ("2026-W01" if query.query_id.endswith("_1") else "2025-W52")
        assert result.bindings[query.query_id]["period_end"] == (
            date(2026, 1, 5) if query.period == "2026-W01" else date(2025, 12, 29)
        )


@pytest.mark.parametrize(
    ("start", "end", "label"),
    [
        (date(2026, 10, 1), date(2026, 11, 1), "2026-10"),  # 1 tháng: nhãn query như cũ
        (date(2026, 7, 1), date(2026, 10, 1), "Q3/2026"),
        (date(2026, 10, 1), date(2027, 1, 1), "Q4/2026"),
        (date(2026, 8, 1), date(2026, 10, 1), "08–09/2026"),
        (date(2026, 8, 1), date(2026, 11, 1), "08–10/2026"),  # 3 tháng nhưng không trùng quý
        (date(2026, 11, 1), date(2027, 2, 1), "11/2026–01/2027"),
        (date(2026, 8, 15), date(2026, 10, 1), None),  # không tròn tháng
        (date(2026, 8, 1), date(2026, 10, 16), None),  # tháng cuối lẻ
        (date(2026, 10, 1), date(2026, 10, 16), None),  # full-grain: nửa tháng không phải "2026-10"
    ],
)
def test_period_label_names_month_spans(start, end, label):
    from src.agents.plan_builder import _period_label

    assert _period_label(start, end, "month") == label


@pytest.mark.parametrize(
    ("channels", "exclude", "scope"),
    [
        (None, None, ""),  # mọi kênh → bỏ cả cụm phạm vi
        (["tiktok"], None, ", chỉ kênh TikTok"),
        (None, ["facebook", "google"], ", không tính Facebook và Google"),
        (["google", "email"], ["tiktok"], ", chỉ kênh Google và Email, không tính TikTok"),
    ],
)
def test_render_interpretation_channel_scope(channels, exclude, scope):
    """Kiểm tra 4 ca phạm vi kênh của câu đề xuất (template contract mục 5 › Proposal)."""
    from src.agents.plan_builder import render_interpretation
    from src.models.schemas import ProposalSlots

    slots = ProposalSlots(metric="reconciled_roas", period="2026-10", channels=channels, exclude_channels=exclude)

    assert render_interpretation(slots, "ROAS đối soát") == f"Ý bạn là: ROAS đối soát tháng 10/2026{scope}?"
    amount = ManagerAmount(op="subtract", amount=20_000_000)
    assert render_interpretation(slots, "Chi phí", amount) == f"Ý bạn là: Chi phí tháng 10/2026, trừ 20.000.000đ{scope}?"


@pytest.mark.parametrize(
    ("start", "end", "text"),
    [
        (date(2026, 10, 1), date(2026, 11, 1), "tháng 10/2026"),
        (date(2026, 9, 1), date(2026, 10, 1), "tháng 9/2026"),  # bỏ số 0 đầu
        (date(2026, 7, 1), date(2026, 10, 1), "Q3/2026"),
        # Review PR #124 mục 6: dải tháng cũng bỏ số 0 đầu như 1 tháng (nhãn gốc "08–09/2026").
        (date(2026, 8, 1), date(2026, 10, 1), "tháng 8–9/2026"),
        (date(2026, 11, 1), date(2027, 2, 1), "tháng 11/2026–1/2027"),  # nhãn gốc "11/2026–01/2027"
    ],
)
def test_render_interpretation_period_from_period_label(start, end, text):
    """Kiểm tra kỳ trong câu đề xuất đi từ nhãn của `_period_label` (tháng / quý / dải tháng, kể cả qua năm)."""
    from src.agents.plan_builder import _period_label, render_interpretation
    from src.models.schemas import ProposalSlots

    slots = ProposalSlots(metric="ad_spend", period=_period_label(start, end, "month"))

    assert render_interpretation(slots, "Chi phí quảng cáo") == f"Ý bạn là: Chi phí quảng cáo {text}?"


def query_metric_span(metric, start, end, scope="total"):
    return PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=PlannerIntent.QUERY_METRIC,
        domains=[domain for domain in Domain if domain in METRIC_REGISTRY[metric].domains],
        metrics=[metric],
        filters=AnalysisFilters(grain="month", period_start=start, period_end=end),
        metric_scope=scope,
    )


def test_cumulative_query_metric_runs_one_query_per_month_and_domain(validator):
    result = build_query_plan(
        query_metric_span("reconciled_roas", date(2026, 7, 1), date(2026, 10, 1)), validator=validator, max_rows_scanned=100
    )
    assert result.status == "ready", result.error
    plan = result.plan
    assert [(query.domain, query.period) for query in plan.queries] == [
        (domain, month) for month in ("2026-07", "2026-08", "2026-09") for domain in ("marketing", "sales")
    ]
    assert plan.operations[-1].args == {"metric": "reconciled_roas", "scope": "total", "period": "Q3/2026"}
    assert "Q3/2026 (cộng dồn 3 tháng)" in plan.summary
    assert result.bindings["q_mkt_2"]["period_start"] == date(2026, 8, 1)
    assert QueryPlan.model_validate(plan.model_dump(mode="json")) == plan


def test_single_month_query_metric_is_unchanged(validator):
    result = build_query_plan(
        query_metric_span("ad_spend", date(2026, 10, 1), date(2026, 11, 1)), validator=validator, max_rows_scanned=100
    )
    assert [query.period for query in result.plan.queries] == ["2026-10"]
    assert "period" not in result.plan.operations[-1].args


def test_cumulative_query_metric_is_capped_at_twelve_months(validator):
    result = build_query_plan(
        query_metric_span("ad_spend", date(2026, 1, 1), date(2027, 2, 1)), validator=validator, max_rows_scanned=100
    )
    assert result.status == "unsupported"


def test_multi_month_window_is_still_unsupported_for_other_capabilities(validator):
    # Chỉ query_metric được cộng dồn; UC03 / compare_period trên Q3 vẫn từ chối như cũ.
    result = build_query_plan(
        uc03(period_start=date(2026, 7, 1), period_end=date(2026, 10, 1)), validator=validator, max_rows_scanned=100
    )
    assert result.status == "unsupported"


def test_query_metric_span_with_partial_first_month_is_unsupported(validator):
    # Lưới an toàn sau Planner: "15/08 → hết tháng 10" không được cộng dồn / gắn nhãn 08–10/2026.
    result = build_query_plan(
        query_metric_span("ad_spend", date(2026, 8, 15), date(2026, 11, 1)), validator=validator, max_rows_scanned=100
    )
    assert result.status == "unsupported"


def test_unsupported_reason_reaches_the_error_message(validator):
    result = build_query_plan(
        PlannerAnalysis.unsupported("Chưa có dữ liệu kênh Zalo."), validator=validator, max_rows_scanned=100
    )
    assert (result.status, result.error.code, result.error.message) == (
        PlannerStatus.UNSUPPORTED, "unsupported", "Chưa có dữ liệu kênh Zalo.",
    )
    assert result.error.suggestions is None


def test_plain_unsupported_keeps_generic_message(validator):
    result = build_query_plan(
        PlannerAnalysis(status=PlannerStatus.UNSUPPORTED), validator=validator, max_rows_scanned=100
    )
    assert result.error.message == "Yêu cầu nằm ngoài phạm vi phân tích hiện tại."


def test_range_spanning_multiple_buckets_is_unsupported(validator):
    result = build_query_plan(
        uc03(period_end=date(2026, 12, 1)), validator=validator, max_rows_scanned=100
    )
    assert result.plan is None
    assert result.error.code == "unsupported"
    assert validator.mock_calls == []


@pytest.mark.parametrize("metric", ["reconciled_roas", "reconciled_revenue"])
def test_compare_exclusion_requires_marketing_and_applies_to_both_periods(validator, metric):
    analysis = uc03(
        exclude_channels=["Facebook"], compare_start=date(2026, 9, 1), compare_end=date(2026, 10, 1)
    )
    analysis.intent = PlannerIntent.COMPARE_PERIOD
    analysis.metrics = [metric]
    if metric == "reconciled_revenue":
        analysis.domains = [Domain.SALES]
    result = build_query_plan(analysis, validator=validator, max_rows_scanned=100)
    if metric == "reconciled_revenue":
        assert result.status == "unsupported"
        assert result.bindings == {}
        assert validator.mock_calls == []
        return

    assert result.plan.params.exclude_channels == ["facebook"]
    assert len(result.plan.queries) == 4
    for query in result.plan.queries:
        bindings = result.bindings[query.query_id]
        if query.domain == Domain.MARKETING:
            assert bindings["exclude_channels"] == ["facebook"]
        else:
            assert "exclude_channels" not in bindings


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("exclusive: true", "exclusive: false", "invalid_template_manifest"),
        ("golden/sql/mkt_spend_by_campaign.sql", "../mkt_spend_by_campaign.sql", "invalid_template_path"),
    ],
)
def test_malformed_manifest_fails_closed(validator, tmp_path, old, new, message):
    manifest = tmp_path / "manifest.yaml"
    manifest.write_text(DEFAULT_MANIFEST.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
    with pytest.raises(TemplateError, match=message):
        build_query_plan(uc03(), selector=TemplateSelector(manifest), validator=validator, max_rows_scanned=100)
    assert validator.mock_calls == []


def test_template_with_missing_bind_is_rejected(validator, tmp_path):
    relative = Path("golden/sql/mkt_spend_by_campaign.sql")
    sql_file = tmp_path / relative
    sql_file.parent.mkdir(parents=True)
    sql_file.write_text(
        (ROOT / relative).read_text(encoding="utf-8").replace(":period_end", "CURRENT_DATE"), encoding="utf-8"
    )
    with pytest.raises(TemplateError, match="template_bind_parameters_mismatch"):
        build_query_plan(
            uc03(), selector=TemplateSelector(root=tmp_path), validator=validator, max_rows_scanned=100
        )
    assert validator.mock_calls == []


def test_template_without_exclusion_refuses_requested_filter(validator, tmp_path):
    relative = Path("golden/sql/mkt_spend_by_campaign.sql")
    sql_file = tmp_path / relative
    sql_file.parent.mkdir(parents=True)
    sql = (ROOT / relative).read_text(encoding="utf-8")
    sql_file.write_text(
        "\n".join(line for line in sql.splitlines() if ":exclude_channels" not in line), encoding="utf-8"
    )
    result = build_query_plan(
        uc03(exclude_channels=["facebook"]),
        selector=TemplateSelector(root=tmp_path),
        validator=validator,
        max_rows_scanned=100,
    )
    assert result.status == "unsupported"
    assert result.plan is None
    assert validator.mock_calls == []


def test_ast_rejection_never_explains_any_query(validator):
    validator.validate_sql.side_effect = [None, WriteNotAllowedError()]
    result = build_query_plan(uc03(), validator=validator, max_rows_scanned=100)
    assert result.plan is None
    assert result.error.code == "write_not_allowed"
    validator.estimate_rows.assert_not_called()


def test_sql_parse_error_never_explains_any_query(validator):
    validator.validate_sql.side_effect = ValueError("parser error")
    with pytest.raises(PlanBuildError, match="sql_validation_failed"):
        build_query_plan(uc03(), validator=validator, max_rows_scanned=100)
    validator.estimate_rows.assert_not_called()


@pytest.mark.parametrize("cost", [-1, True, None, RuntimeError("source unavailable")])
def test_invalid_estimate_never_produces_plan(validator, cost):
    validator.estimate_rows.side_effect = [cost]
    with pytest.raises(PlanBuildError, match="sql_cost_estimation_failed"):
        build_query_plan(uc03(), validator=validator, max_rows_scanned=100)


def test_over_cost_keeps_estimates_in_blocked_plan(validator):
    validator.estimate_rows.side_effect = [50, 101]
    result = build_query_plan(uc03(), validator=validator, max_rows_scanned=100)
    assert result.status == result.plan.status == result.error.code == "too_broad"
    assert [query.est_cost.rows_scanned for query in result.plan.queries] == [50, 101]


def query_metric(scope):
    return PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=PlannerIntent.QUERY_METRIC,
        domains=[Domain.MARKETING],
        metrics=["ad_spend"],
        metric_scope=scope,
        filters=AnalysisFilters(period_start=date(2026, 10, 1), period_end=date(2026, 11, 1)),
    )


@pytest.mark.parametrize("scope", ["total", "campaign"])
def test_runtime_query_metric_carries_metric_and_scope_args(validator, scope):
    result = build_query_plan(query_metric(scope), validator=validator, max_rows_scanned=100)
    assert result.status == PlannerStatus.READY and result.proposal is None
    plan = result.plan
    assert plan.status == "awaiting_approval"
    operation = plan.operations[-1]
    assert operation.op == "query_metric"
    assert operation.args == {"metric": "ad_spend", "scope": scope}
    assert [(query.query_id, query.template_id) for query in plan.queries] == [("q_mkt_1", "mkt_spend_by_campaign")]


def test_real_registry_builds_query_metric_plan_and_keeps_uc03_args(validator):
    result = build_query_plan(query_metric("total"), validator=validator, max_rows_scanned=100)
    assert result.proposal is None and result.error is None
    assert result.plan.operations[-1].op == "query_metric"
    assert result.plan.operations[-1].args == {"metric": "ad_spend", "scope": "total"}
    assert validator.mock_calls  # plan runtime thì SQL mẫu được validate trước Gate 1
    assert build_query_plan(uc03(), validator=validator, max_rows_scanned=100).plan.operations[-1].args == {}


@pytest.mark.parametrize(
    ("start", "end", "grain", "label"),
    [
        (date(2026, 10, 1), date(2026, 11, 1), "month", "2026-10"),
        (date(2026, 12, 1), date(2027, 1, 1), "month", "2026-12"),
        (date(2026, 1, 12), date(2026, 1, 19), "week", "2026-W03"),
        (date(2026, 10, 1), date(2026, 10, 16), "month", None),  # 01/10 → 15/10: không phải cả tháng
        (date(2026, 10, 15), date(2026, 10, 16), "month", None),  # một ngày
        (date(2026, 1, 13), date(2026, 1, 20), "week", None),  # 7 ngày nhưng không bắt đầu từ thứ Hai
    ],
)
def test_period_label_only_labels_whole_grain_periods(start, end, grain, label):
    """Kiểm tra lưới an toàn _period_label: chỉ trả nhãn khi kỳ tròn grain, khoảng ngày lẻ trả None."""
    from src.agents.plan_builder import _period_label

    assert _period_label(start, end, grain) == label
