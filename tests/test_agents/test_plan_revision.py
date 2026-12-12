import json
import time
from datetime import date
from decimal import Decimal
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents.capability_parameters import RankingParameters, ThresholdParameters, trend_windows
from src.agents.capability_registry import CAPABILITY_REGISTRY
from src.agents.plan_builder import PlanBuildError, QueryValidator, WriteNotAllowedError, build_query_plan
from src.agents.plan_revision import (
    _apply_changes,
    _baseline_analysis,
    _exclusion_fast_path,
    _low_ratio_fast_path,
    _period_fast_path,
    _ranking_fast_path,
    _threshold_fast_path,
    revise_query_plan,
)
from src.agents.planner import (
    AnalysisFilters,
    PlannerAnalysis,
    PlannerError,
    PlannerTicket,
    channel_wording_issue,
)
from src.agents.query_registry import Domain, PlannerIntent
from src.models.schemas import PlannerStatus, QueryPlanStatus

TICKET = PlannerTicket(question="Đối soát ROAS tháng 10/2026 cho Meta", period_hint="2026-10")


@pytest.fixture
def guard():
    validator = Mock(spec_set=QueryValidator)
    validator.estimate_rows.return_value = 10
    return validator


def initial_plan(guard, *, comparing=False, compare_metric="reconciled_roas"):
    analysis = PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=PlannerIntent.COMPARE_PERIOD if comparing else PlannerIntent.ROAS_GAP,
        domains=[Domain.MARKETING] if comparing and compare_metric == "reported_roas" else [Domain.MARKETING, Domain.SALES],
        metrics=[compare_metric] if comparing else ["reported_roas", "reconciled_roas"],
        filters=AnalysisFilters(
            period_start=date(2026, 10, 1),
            period_end=date(2026, 11, 1),
            compare_start=date(2026, 9, 1) if comparing else None,
            compare_end=date(2026, 10, 1) if comparing else None,
            channels=["Meta"],
            low_ratio=None if comparing else 0.65,
        ),
    )
    plan = build_query_plan(analysis, validator=guard, max_rows_scanned=100, revision=3).plan
    guard.reset_mock()
    return plan


def classifier(status="ready", **changes):
    payload = {"status": status}
    if changes:
        payload["changes"] = changes
    return Mock(ainvoke=AsyncMock(return_value=AIMessage(content=json.dumps(payload))))


async def revise(guard, plan, feedback, llm, *, revision=4):
    return await revise_query_plan(
        TICKET,
        plan,
        feedback,
        revision=revision,
        validator=guard,
        max_rows_scanned=100,
        llm=llm,
    )


@pytest.mark.parametrize(
    ("feedback", "change", "expected"),
    [
        ("Loại thêm Facebook", {"action": "add", "channels": ["Facebook"]}, ["google", "facebook"]),
        ("Loại thêm TikTok", {"action": "add", "channels": ["TikTok"]}, ["google", "tiktok"]),
        ("Không loại Google nữa", {"action": "remove", "channels": ["Google"]}, None),
        ("Bỏ toàn bộ điều kiện loại trừ", {"action": "clear"}, None),
        ("Chỉ loại Facebook và TikTok", {"action": "replace", "channels": ["Facebook", "TikTok"]}, ["facebook", "tiktok"]),
    ],
)
async def test_revise_exclusion_with_existing_filter(guard, feedback, change, expected):
    plan = initial_plan(guard)
    plan.params.exclude_channels = ["google"]
    built = await revise(guard, plan, feedback, classifier(exclude_channels=change))
    assert built.plan.revision == 4
    assert built.plan.status == "awaiting_approval"
    assert built.plan.metrics == plan.metrics
    assert built.plan.params.model_dump() == plan.params.model_dump() | {"exclude_channels": expected}
    assert plan.params.exclude_channels == ["google"]
    assert built.bindings["q_mkt_1"]["exclude_channels"] == expected
    assert "exclude_channels" not in built.bindings["q_sales_1"]
    assert guard.validate_sql.call_count == guard.estimate_rows.call_count == 2


async def test_revise_unrelated_filter_keeps_exclusion(guard):
    plan = initial_plan(guard)
    plan.params.exclude_channels = ["facebook"]
    built = await revise(guard, plan, "Đổi ngưỡng 80%", classifier(low_ratio="ngưỡng 80%"))
    assert built.plan.params.exclude_channels == ["facebook"]
    assert built.plan.params.low_ratio == 0.8


@pytest.mark.parametrize(
    ("feedback", "changes"),
    [
        ("Chỉ đổi ngưỡng 80%", {"low_ratio": "ngưỡng 80%", "exclude_channels": {"action": "clear"}}),
        ("Giữ nguyên bộ lọc kênh Meta và Facebook, đổi ngưỡng 80%",
         {"low_ratio": "ngưỡng 80%", "channels": ["Facebook"]}),
        ("Không loại TikTok nữa", {"exclude_channels": {"action": "add", "channels": ["TikTok"]}}),
        ("Loại thêm TikTok và Google", {"exclude_channels": {"action": "add", "channels": ["TikTok"]}}),
        ("Giữ kỳ tháng 11/2026, đổi ngưỡng 80%", {"period": "tháng 11/2026", "low_ratio": "ngưỡng 80%"}),
    ],
)
async def test_revise_rejects_ungrounded_filter_edit(guard, feedback, changes):
    plan = initial_plan(guard)
    plan.params.exclude_channels = ["facebook"]
    built = await revise(guard, plan, feedback, classifier(**changes))
    assert built.status == "needs_clarification"
    assert built.plan is None
    assert guard.mock_calls == []


async def test_explicit_keep_scope_preserves_both_channel_lists(guard):
    plan = initial_plan(guard)
    plan.params.exclude_channels = ["facebook"]
    built = await revise(
        guard, plan, "Giữ nguyên bộ lọc kênh, chỉ đổi ngưỡng 80%", classifier(low_ratio="ngưỡng 80%")
    )
    assert built.plan.params.model_dump() == plan.params.model_dump() | {"low_ratio": 0.8}


async def test_revise_remove_one_exclusion_keeps_other_channels(guard):
    plan = initial_plan(guard)
    plan.params.exclude_channels = ["facebook", "tiktok"]
    built = await revise(
        guard, plan, "Không loại Facebook nữa", classifier(exclude_channels={"action": "remove", "channels": ["Facebook"]})
    )
    assert built.plan.params.exclude_channels == ["tiktok"]


async def test_revise_legacy_plan_without_exclusion_field(guard):
    plan = initial_plan(guard)
    saved = plan.model_dump(mode="json")
    del saved["params"]["exclude_channels"]
    legacy = type(plan).model_validate(saved)
    built = await revise(
        guard, legacy, "Loại thêm Facebook", classifier(exclude_channels={"action": "add", "channels": ["Facebook"]})
    )
    assert built.plan.params.channels == legacy.params.channels
    assert built.plan.params.exclude_channels == ["facebook"]


async def test_revise_conflicting_filters_refuses_before_validation(guard):
    plan = initial_plan(guard)
    plan.params.channels = ["facebook"]
    built = await revise(
        guard, plan, "Loại thêm Facebook", classifier(exclude_channels={"action": "add", "channels": ["Facebook"]})
    )
    assert built.status == "needs_clarification"
    assert built.plan is None
    assert guard.mock_calls == []
async def test_channel_only_rebuilds_validated_plan_without_execution(guard):
    plan = initial_plan(guard)
    llm = classifier(channels=["Google Ads"])
    built = await revise(guard, plan, "Đổi kênh sang Google Ads", llm)

    assert built.status == PlannerStatus.READY
    assert built.plan.status == QueryPlanStatus.AWAITING_APPROVAL
    assert built.plan.revision == 4
    assert plan.revision == 3
    assert plan.params.channels == ["Meta"]
    assert built.plan.params.model_dump() == plan.params.model_dump() | {"channels": ["google"]}
    assert built.plan.metrics == plan.metrics
    assert built.plan.domains == plan.domains
    assert built.plan.operations == plan.operations
    assert built.bindings["q_mkt_1"]["channels"] == ["google"]
    assert all("Google Ads" not in query.sql for query in built.plan.queries)
    assert [call[0] for call in guard.mock_calls] == ["validate_sql", "validate_sql", "estimate_rows", "estimate_rows"]
    messages = llm.ainvoke.call_args.args[0]
    context = json.loads(messages[1].content)
    assert context["original_ticket"]["question"] == TICKET.question
    assert context["current_analysis"]["filters"]["channels"] == ["Meta"]
    assert context["analyst_feedback"] == "Đổi kênh sang Google Ads"


@pytest.mark.parametrize(("feedback", "written", "expected"), [
    ("Chỉ lấy gg", ["gg"], ["google"]),
    ("Chỉ lấy fb và TikTok", ["fb", "TikTok"], ["facebook", "tiktok"]),
    ("Chỉ lấy fb ads", ["fb ads"], ["facebook"]),
    ("Chỉ lấy e-mail", ["e-mail"], ["email"]),
])
async def test_include_channel_alias_becomes_catalog_name(guard, feedback, written, expected):
    # Was channels=["gg"]: SQL lọc chuỗi "gg" nên ra 0 dòng.
    built = await revise(guard, initial_plan(guard), feedback, classifier(channels=written))
    assert built.status == PlannerStatus.READY
    assert built.plan.params.channels == expected
    assert built.bindings["q_mkt_1"]["channels"] == expected


async def test_period_replaces_old_ticket_hint_and_preserves_filters(guard):
    plan = initial_plan(guard)
    built = await revise(guard, plan, "Đổi kỳ sang tháng 11/2026", classifier(period="tháng 11/2026"))
    assert built.plan.params.model_dump() == plan.params.model_dump() | {
        "period_start": date(2026, 11, 1),
        "period_end": date(2026, 12, 1),
    }
    assert {query.period for query in built.plan.queries} == {"2026-11"}
    assert built.bindings["q_mkt_1"]["period_end"] == date(2026, 12, 1)


@pytest.mark.parametrize(
    ("feedback", "llm", "status"),
    [
        ("Đổi sang kỳ gần đây", classifier("needs_clarification"), PlannerStatus.NEEDS_CLARIFICATION),
        ("Đổi sang tháng 11", classifier(period="tháng 11"), PlannerStatus.NEEDS_CLARIFICATION),
        ("Chạy SQL ngay", classifier("unsupported"), PlannerStatus.UNSUPPORTED),
        ("Chỉ dùng ad_spend", classifier(metric="ad_spend"), PlannerStatus.UNSUPPORTED),
    ],
)
async def test_business_outcome_does_not_build_plan(guard, feedback, llm, status):
    built = await revise(guard, initial_plan(guard), feedback, llm)
    assert built.status == built.error.code == status
    assert built.plan is None
    assert not built.bindings
    assert not guard.mock_calls
    if status == PlannerStatus.NEEDS_CLARIFICATION:
        assert built.error.suggestions


async def test_revision_must_follow_current_revision(guard):
    llm = classifier(channels=["Google Ads"])
    with pytest.raises(PlanBuildError, match="invalid_revision"):
        await revise(guard, initial_plan(guard), "Đổi kênh sang Google Ads", llm, revision=5)
    llm.ainvoke.assert_not_called()
    assert not guard.mock_calls


async def test_guard_rejection_stops_before_cost_estimation(guard):
    plan = initial_plan(guard)
    guard.validate_sql.side_effect = WriteNotAllowedError("write_not_allowed")
    built = await revise(guard, plan, "Đổi kênh sang Google Ads", classifier(channels=["Google Ads"]))
    assert built.status == PlannerStatus.UNSUPPORTED
    assert built.error.code == "write_not_allowed"
    assert built.plan is None
    guard.estimate_rows.assert_not_called()


@pytest.mark.parametrize(
    "content",
    [
        "invalid JSON",
        '{"status":"ready","changes":{"sql":"SELECT 1"}}',
        '{"status":"ready","changes":{"channels":["TikTok"]}}',
    ],
)
async def test_invalid_llm_output_is_retried_then_asks_back(guard, content, caplog):
    plan = initial_plan(guard)
    llm = Mock(ainvoke=AsyncMock(side_effect=[AIMessage(content=content), AIMessage(content=content)]))
    with caplog.at_level("WARNING", logger="ai20k.plan_revision"):
        built = await revise(guard, plan, "Đổi kênh sang Google Ads", llm)
    assert llm.ainvoke.await_count == 2
    assert built.status == built.error.code == PlannerStatus.NEEDS_CLARIFICATION
    assert built.error.suggestions and built.plan is None
    assert not guard.mock_calls
    assert "plan_revision_invalid_output attempts=2 validation_errors=" in caplog.text


async def test_ungrounded_llm_value_asks_back_with_validation_errors(guard, caplog):
    # LLM luôn trả kênh không có trong góp ý → ungrounded_revision_value cả 2 lượt.
    llm = classifier(channels=["TikTok"])
    with caplog.at_level("WARNING", logger="ai20k.plan_revision"):
        built = await revise(guard, initial_plan(guard), "Đổi kênh sang Google Ads", llm)
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION and built.plan is None
    assert llm.ainvoke.await_count == 2
    assert "validation_errors=ungrounded_revision_value,ungrounded_revision_value" in caplog.text


async def test_provider_failure_still_raises(guard):
    llm = Mock(ainvoke=AsyncMock(side_effect=RuntimeError("boom")))
    with pytest.raises(PlannerError, match="provider_request_failed"):
        await revise(guard, initial_plan(guard), "Đổi kênh sang Google Ads", llm)
    assert llm.ainvoke.await_count == 1
    assert not guard.mock_calls


@pytest.mark.parametrize("compare_metric", ["reported_roas", "reconciled_roas"])
async def test_compare_revision_preserves_single_domain_runtime(guard, compare_metric):
    plan = initial_plan(guard, comparing=True, compare_metric=compare_metric)
    plan = type(plan).model_validate_json(plan.model_dump_json())
    built = await revise(
        guard,
        plan,
        "Đổi metric sang ad_spend và kỳ đối chiếu sang 2026-08",
        classifier(metric="ad_spend", compare_period="2026-08"),
    )
    assert built.status == PlannerStatus.READY and built.proposal is None
    assert built.plan.revision == 4 and built.plan.status == QueryPlanStatus.AWAITING_APPROVAL
    assert built.plan.metrics == ["ad_spend"] and built.plan.domains == [Domain.MARKETING]
    assert built.plan.params.period_start == plan.params.period_start
    assert built.plan.params.compare_start == date(2026, 8, 1)
    assert built.plan.params.channels == ["Meta"]
    assert built.bindings["q_mkt_2"]["period_start"] == date(2026, 8, 1)
    assert guard.validate_sql.call_count == 1 and guard.estimate_rows.call_count == 2


async def test_uc03_low_ratio_can_change(guard):
    built = await revise(guard, initial_plan(guard), "Dùng ngưỡng 80%", classifier(low_ratio="ngưỡng 80%"))
    assert built.plan.params.low_ratio == 0.8


# Issue #82 P1: 4 intent metric phải giữ ranking / ngưỡng / scope khi Revise (Enrichment, Not Replacement).
_TREND_START, _TREND_END = date(2026, 8, 1), date(2026, 11, 1)
METRIC_INTENT_PARAMS = {
    PlannerIntent.QUERY_METRIC: {"metric_scope": "total"},
    PlannerIntent.RANK_METRIC: {"ranking": RankingParameters(limit=3, direction="desc")},
    PlannerIntent.FILTER_METRIC: {
        "threshold": ThresholdParameters(operator="gt", value=Decimal("1000000"), unit="VND"),
    },
    PlannerIntent.TREND_ANALYSIS: {
        "trend_periods": trend_windows(_TREND_START, _TREND_END, "month", minimum=3, maximum=12),
    },
}


def metric_plan(guard, intent, metric="ad_spend", **params):
    """Build a revision-3 plan for a metric intent; ``params`` override METRIC_INTENT_PARAMS."""
    trend = intent == PlannerIntent.TREND_ANALYSIS
    analysis = PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=intent,
        domains=[Domain.MARKETING],
        metrics=[metric],
        filters=AnalysisFilters(
            grain="month",
            period_start=_TREND_START if trend else date(2026, 10, 1),
            period_end=_TREND_END if trend else date(2026, 11, 1),
        ),
        **(METRIC_INTENT_PARAMS[intent] | params),
    )
    plan = build_query_plan(analysis, validator=guard, max_rows_scanned=100, revision=3).plan
    guard.reset_mock()
    return plan


@pytest.mark.parametrize("intent", list(METRIC_INTENT_PARAMS))
@pytest.mark.parametrize(
    ("edit", "changes", "params_update"),
    [
        ("period", {}, {}),  # điền theo intent trong test
        ("include", {"channels": ["Google Ads"]}, {"channels": ["google"]}),
        ("exclude", {"exclude_channels": {"action": "add", "channels": ["Facebook"]}}, {"exclude_channels": ["facebook"]}),
    ],
)
async def test_metric_intent_revision_keeps_capability_parameters(guard, intent, edit, changes, params_update):
    plan = metric_plan(guard, intent)
    feedback = {"include": "Chỉ lấy kênh Google Ads", "exclude": "Loại thêm Facebook"}.get(edit)
    if edit == "period":
        trend = intent == PlannerIntent.TREND_ANALYSIS
        # Trend cần ≥ 3 kỳ nên đổi sang cả quý; intent còn lại đổi sang 1 tháng như repro trong issue.
        value = "quý 3/2026" if trend else "2026-09"
        feedback, changes = f"Đổi kỳ sang {value}", {"period": value}
        params_update = {
            "period_start": date(2026, 7, 1) if trend else date(2026, 9, 1),
            "period_end": date(2026, 10, 1),
        }

    built = await revise(guard, plan, feedback, classifier(**changes))

    assert built.status == PlannerStatus.READY, built.error
    assert built.plan.revision == 4 and built.plan.status == QueryPlanStatus.AWAITING_APPROVAL
    assert built.plan.metrics == plan.metrics and built.plan.domains == plan.domains
    assert built.plan.params.model_dump() == plan.params.model_dump() | params_update
    before, after = plan.operations[-1], built.plan.operations[-1]
    assert after.op == before.op
    # metric / scope / limit / direction / ngưỡng giữ nguyên; chỉ nhãn kỳ của trend được tính lại.
    assert {k: v for k, v in after.args.items() if k != "periods"} == {
        k: v for k, v in before.args.items() if k != "periods"
    }
    if intent == PlannerIntent.TREND_ANALYSIS and edit == "period":
        assert after.args["periods"] == ["2026-07", "2026-08", "2026-09"]


@pytest.mark.parametrize("intent", list(METRIC_INTENT_PARAMS))
async def test_llm_payload_hides_capability_parameters(guard, intent):
    llm = classifier(channels=["Google Ads"])
    built = await revise(guard, metric_plan(guard, intent), "Chỉ lấy kênh Google Ads", llm)
    context = json.loads(llm.ainvoke.call_args.args[0][1].content)
    hidden = {"ranking", "threshold", "metric_scope", "trend_periods"}
    assert hidden.isdisjoint(context["current_analysis"])
    assert context["current_analysis"]["metrics"] == ["ad_spend"]
    # Ẩn khỏi LLM nhưng plan vẫn giữ tham số.
    assert built.status == PlannerStatus.READY


def unused_llm():
    """LLM mock để khẳng định đường tắt đổi kỳ không gọi LLM."""
    return Mock(ainvoke=AsyncMock(side_effect=AssertionError("LLM must not be called")))


@pytest.mark.parametrize("feedback", ["Đổi sang tháng 9/2026", "Kỳ: tháng 9/2026", "Đổi kỳ sang 2026-09"])
async def test_period_fast_path_skips_llm_and_keeps_ranking(guard, feedback, caplog):
    plan = metric_plan(guard, PlannerIntent.RANK_METRIC)
    llm = unused_llm()
    with caplog.at_level("INFO", logger="ai20k.plan_revision"):
        built = await revise(guard, plan, feedback, llm)
    llm.ainvoke.assert_not_awaited()
    assert built.status == PlannerStatus.READY
    assert built.plan.params.model_dump() == plan.params.model_dump() | {
        "period_start": date(2026, 9, 1), "period_end": date(2026, 10, 1),
    }
    assert built.plan.operations[-1].args == plan.operations[-1].args  # top 3 desc giữ nguyên
    assert "plan_revision_fast_path intent=rank_metric status=ready" in caplog.text


async def test_period_fast_path_uc03_keeps_low_ratio(guard):
    plan = initial_plan(guard)
    llm = unused_llm()
    built = await revise(guard, plan, "Đổi sang tháng 9/2026", llm)
    llm.ainvoke.assert_not_awaited()
    assert built.plan.params.model_dump() == plan.params.model_dump() | {
        "period_start": date(2026, 9, 1), "period_end": date(2026, 10, 1),
    }


async def test_period_fast_path_trend_range(guard):
    plan = metric_plan(guard, PlannerIntent.TREND_ANALYSIS)
    llm = unused_llm()
    built = await revise(guard, plan, "Đổi kỳ từ tháng 7/2026 đến tháng 9/2026", llm)
    llm.ainvoke.assert_not_awaited()
    assert built.status == PlannerStatus.READY
    assert built.plan.operations[-1].args["periods"] == ["2026-07", "2026-08", "2026-09"]


async def test_period_fast_path_trend_single_month_asks_back(guard):
    llm = unused_llm()
    built = await revise(guard, metric_plan(guard, PlannerIntent.TREND_ANALYSIS), "Đổi kỳ sang 2026-09", llm)
    llm.ainvoke.assert_not_awaited()
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION
    assert built.plan is None and not guard.mock_calls


@pytest.mark.parametrize(
    ("plan_factory", "feedback"),
    [
        # Còn chữ khác ngoài kỳ → không đi đường tắt.
        (lambda guard: metric_plan(guard, PlannerIntent.RANK_METRIC), "Đổi sang tháng 9/2026 và chỉ lấy TikTok"),
        # Intent so sánh kỳ có 2 kỳ → luôn để LLM phân vai kỳ chính / kỳ đối chiếu.
        (lambda guard: initial_plan(guard, comparing=True), "Đổi sang tháng 9/2026"),
    ],
)
async def test_period_fast_path_falls_back_to_llm(guard, plan_factory, feedback):
    llm = classifier("needs_clarification")
    built = await revise(guard, plan_factory(guard), feedback, llm)
    assert llm.ainvoke.await_count == 1
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION


@pytest.mark.parametrize("feedback", ["Bỏ Facebook ra", "Không tính Facebook"])
async def test_exclusion_fast_path_skips_llm(guard, feedback, caplog):
    plan = metric_plan(guard, PlannerIntent.RANK_METRIC)
    plan.params.exclude_channels = ["google"]
    llm = unused_llm()
    with caplog.at_level("INFO", logger="ai20k.plan_revision"):
        built = await revise(guard, plan, feedback, llm)
    llm.ainvoke.assert_not_awaited()
    assert built.status == PlannerStatus.READY
    # Như action add: giữ kênh đã loại, thêm kênh mới; ranking giữ nguyên.
    assert built.plan.params.model_dump() == plan.params.model_dump() | {"exclude_channels": ["google", "facebook"]}
    assert built.plan.operations[-1].args == plan.operations[-1].args
    assert "kind=exclude_channels" in caplog.text


async def test_low_ratio_fast_path_uc03_skips_llm(guard, caplog):
    plan = initial_plan(guard)
    llm = unused_llm()
    with caplog.at_level("INFO", logger="ai20k.plan_revision"):
        built = await revise(guard, plan, "Ngưỡng 80%", llm)
    llm.ainvoke.assert_not_awaited()
    assert built.plan.params.model_dump() == plan.params.model_dump() | {"low_ratio": 0.8}
    assert "kind=low_ratio" in caplog.text


@pytest.mark.parametrize(
    ("plan_factory", "feedback"),
    [
        # Loại kênh + chỉ lấy kênh: 2 việc → LLM.
        (lambda guard: metric_plan(guard, PlannerIntent.RANK_METRIC), "Bỏ Facebook ra, chỉ lấy TikTok"),
        # Ngưỡng kèm phạm vi kênh: sót "cho TikTok" → LLM.
        (initial_plan, "Ngưỡng 80% cho TikTok"),
        # Rank không có low_ratio → không đi đường tắt ngưỡng.
        (lambda guard: metric_plan(guard, PlannerIntent.RANK_METRIC), "Ngưỡng 80%"),
    ],
)
async def test_single_edit_fast_paths_fall_back_to_llm(guard, plan_factory, feedback):
    llm = classifier("needs_clarification")
    built = await revise(guard, plan_factory(guard), feedback, llm)
    assert llm.ainvoke.await_count == 1
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION


@pytest.mark.parametrize(
    ("baseline_direction", "feedback", "expected"),
    [
        ("asc", "Lấy top 5", {"limit": 5, "direction": "asc"}),  # "top" không phải từ hướng → giữ tăng dần
        ("desc", "Xếp tăng dần", {"limit": 3, "direction": "asc"}),  # chỉ đổi direction
        ("desc", "Đổi thành 5 chiến dịch thấp nhất", {"limit": 5, "direction": "asc"}),
    ],
)
async def test_ranking_fast_path_changes_only_mentioned_part(guard, baseline_direction, feedback, expected, caplog):
    plan = metric_plan(guard, PlannerIntent.RANK_METRIC, ranking=RankingParameters(limit=3, direction=baseline_direction))
    llm = unused_llm()
    with caplog.at_level("INFO", logger="ai20k.plan_revision"):
        built = await revise(guard, plan, feedback, llm)
    llm.ainvoke.assert_not_awaited()
    assert built.status == PlannerStatus.READY
    assert built.plan.operations[-1].args == {"metric": "ad_spend", **expected}
    assert built.plan.params.model_dump() == plan.params.model_dump()
    assert "kind=ranking" in caplog.text


@pytest.mark.parametrize(
    ("metric", "threshold", "feedback", "expected"),
    [
        # Không có toán tử → giữ "gt" cũ, chỉ đổi giá trị.
        ("ad_spend", None, "Ngưỡng 300 triệu", {"operator": "gt", "value": "300000000", "unit": "VND"}),
        ("ad_spend", None, "Chỉ lấy trên 300 triệu", {"operator": "gt", "value": "300000000", "unit": "VND"}),
        (
            "reported_roas", ThresholdParameters(operator="lt", value=Decimal("2"), unit="ratio"),
            "Ngưỡng 2.5", {"operator": "lt", "value": "2.5", "unit": "ratio"},
        ),
        # Was eq 2: chỉ "bằng 2" được đọc thành toán tử.
        ("reported_roas", ThresholdParameters(operator="gt", value=Decimal("2"), unit="ratio"), "Chỉ lấy lớn hơn hoặc bằng 2",
         {"operator": "gte", "value": "2", "unit": "ratio"}),
        ("reported_roas", ThresholdParameters(operator="gt", value=Decimal("2"), unit="ratio"), "Chỉ lấy thấp hơn hoặc bằng 1.5",
         {"operator": "lte", "value": "1.5", "unit": "ratio"}),
    ],
)
async def test_threshold_fast_path_skips_llm(guard, metric, threshold, feedback, expected):
    params = {"threshold": threshold} if threshold else {}
    plan = metric_plan(guard, PlannerIntent.FILTER_METRIC, metric, **params)
    llm = unused_llm()
    built = await revise(guard, plan, feedback, llm)
    llm.ainvoke.assert_not_awaited()
    assert built.status == PlannerStatus.READY
    assert built.plan.operations[-1].args == {"metric": metric, **expected}


@pytest.mark.parametrize(("feedback", "expected"), [("Đổi tỷ lệ thấp thành 0.8", 0.8), ("Ngưỡng 80%.", 0.8)])
async def test_low_ratio_fast_path_label_forms(guard, feedback, expected):
    plan = initial_plan(guard)
    llm = unused_llm()
    built = await revise(guard, plan, feedback, llm)
    llm.ainvoke.assert_not_awaited()
    assert built.plan.params.model_dump() == plan.params.model_dump() | {"low_ratio": expected}


@pytest.mark.parametrize(
    ("plan_factory", "feedback"),
    [
        # Sót "theo doanh thu" → LLM.
        (lambda guard: metric_plan(guard, PlannerIntent.RANK_METRIC), "Lấy top 5 theo doanh thu"),
        # Filter metric tỷ lệ nhưng góp ý ghi số tiền → khác đơn vị → LLM.
        (
            lambda guard: metric_plan(
                guard, PlannerIntent.FILTER_METRIC, "reported_roas",
                threshold=ThresholdParameters(operator="lt", value=Decimal("2"), unit="ratio"),
            ),
            "Ngưỡng 300 triệu",
        ),
    ],
)
async def test_capability_fast_paths_fall_back_to_llm(guard, plan_factory, feedback):
    llm = classifier("needs_clarification")
    built = await revise(guard, plan_factory(guard), feedback, llm)
    assert llm.ainvoke.await_count == 1
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION


RATIO_THRESHOLD = ThresholdParameters(operator="gt", value=Decimal("2"), unit="ratio")


@pytest.mark.parametrize(
    ("feedback", "change", "expected"),
    [
        ("Cho mình xem 7 cái thôi", {"limit": "7"}, {"limit": 7, "direction": "desc"}),
        ("Đảo lại, xem mấy chiến dịch chi ít nhất", {"direction": "asc"}, {"limit": 3, "direction": "asc"}),
        ("Chỉ lấy 7 chiến dịch tăng dần", {"limit": "7", "direction": "asc"}, {"limit": 7, "direction": "asc"}),
    ],
)
async def test_llm_ranking_change_keeps_unmentioned_part(guard, feedback, change, expected):
    plan = metric_plan(guard, PlannerIntent.RANK_METRIC)  # baseline top 3 desc
    llm = classifier(ranking=change)
    built = await revise(guard, plan, feedback, llm)
    assert llm.ainvoke.await_count == 1
    assert built.status == PlannerStatus.READY, built.error
    assert built.plan.operations[-1].args == {"metric": "ad_spend", **expected}


@pytest.mark.parametrize(
    ("metric", "threshold", "feedback", "change", "expected"),
    [
        # Không có từ toán tử → giữ "gt" cũ; "450tr" đọc thành 450 triệu.
        ("ad_spend", None, "Hạ mốc xuống 450tr", {"value": "450tr"},
         {"operator": "gt", "value": "450000000", "unit": "VND"}),
        ("reported_roas", RATIO_THRESHOLD, "Giờ lấy mấy cái dưới 1.8 thôi", {"operator": "lt", "value": "1.8"},
         {"operator": "lt", "value": "1.8", "unit": "ratio"}),
        # "mấy cái" là chữ thừa → không đi đường tắt, phải qua LLM.
        ("ad_spend", None, "Chỉ lấy mấy cái không quá 200 triệu", {"operator": "lte", "value": "200 triệu"},
         {"operator": "lte", "value": "200000000", "unit": "VND"}),
    ],
)
async def test_llm_threshold_change_parses_value_by_baseline_unit(guard, metric, threshold, feedback, change, expected):
    params = {"threshold": threshold} if threshold else {}
    plan = metric_plan(guard, PlannerIntent.FILTER_METRIC, metric, **params)
    llm = classifier(threshold=change)
    built = await revise(guard, plan, feedback, llm)
    assert llm.ainvoke.await_count == 1
    assert built.status == PlannerStatus.READY, built.error
    assert built.plan.operations[-1].args == {"metric": metric, **expected}


@pytest.mark.parametrize(
    ("intent", "changes", "feedback"),
    [
        (PlannerIntent.QUERY_METRIC, {"ranking": {"limit": "7"}}, "Cho mình xem 7 cái thôi"),
        (PlannerIntent.RANK_METRIC, {"threshold": {"value": "450tr"}}, "Hạ mốc xuống 450tr"),
    ],
)
async def test_capability_change_on_wrong_intent_is_unsupported(guard, intent, changes, feedback):
    built = await revise(guard, metric_plan(guard, intent), feedback, classifier(**changes))
    assert built.status == PlannerStatus.UNSUPPORTED and built.plan is None


@pytest.mark.parametrize(
    ("plan_intent", "feedback", "changes"),
    [
        # LLM trả asc nhưng góp ý nói "cao nhất" → hỏi lại.
        (PlannerIntent.RANK_METRIC, "Xem mấy chiến dịch chi cao nhất", {"ranking": {"direction": "asc"}}),
        # "top" không phải từ hướng.
        (PlannerIntent.RANK_METRIC, "Lấy bottom 5 chiến dịch", {"ranking": {"limit": "5", "direction": "asc"}}),
        # LLM trả gt nhưng góp ý nói "dưới" ("mấy cái" là chữ thừa → không đi đường tắt).
        (PlannerIntent.FILTER_METRIC, "Lấy mấy cái dưới 450tr", {"threshold": {"operator": "gt", "value": "450tr"}}),
        # Giá trị không đọc được theo đơn vị VND → hỏi lại.
        (PlannerIntent.FILTER_METRIC, "Hạ mốc xuống 1.8", {"threshold": {"value": "1.8"}}),
    ],
)
async def test_ungrounded_capability_change_asks_back(guard, plan_intent, feedback, changes):
    built = await revise(guard, metric_plan(guard, plan_intent), feedback, classifier(**changes))
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION and built.plan is None
    assert not guard.mock_calls


async def test_llm_capability_value_must_be_copied_from_feedback(guard):
    # "8" không có trong góp ý → ungrounded cả 2 lượt → hỏi lại (không 502).
    llm = classifier(ranking={"limit": "8"})
    built = await revise(guard, metric_plan(guard, PlannerIntent.RANK_METRIC), "Cho mình xem 7 cái thôi", llm)
    assert llm.ainvoke.await_count == 2
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION


# ----- Grounding theo giá trị chuẩn hóa (kỳ, low_ratio, kênh) -----


async def test_period_read_from_feedback_not_llm_string(guard):
    # LLM trả "2026-11-01" (1 ngày) nhưng code đọc kỳ từ góp ý; "tháng 10" thiếu năm bị bỏ qua.
    plan = metric_plan(guard, PlannerIntent.RANK_METRIC)
    llm = classifier(period="2026-11-01")
    built = await revise(guard, plan, "Đổi sang tháng 11/2026 thay vì tháng 10", llm)
    assert llm.ainvoke.await_count == 1
    assert built.status == PlannerStatus.READY, built.error
    assert (built.plan.params.period_start, built.plan.params.period_end) == (date(2026, 11, 1), date(2026, 12, 1))


async def test_period_without_any_period_in_feedback_asks_back(guard):
    llm = classifier(period="2026-11-01")
    built = await revise(guard, metric_plan(guard, PlannerIntent.RANK_METRIC), "Đổi qua kỳ mới nhé", llm)
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION and built.plan is None


@pytest.mark.parametrize(
    ("feedback", "value", "expected"),
    [
        ("Đổi kỳ sang tháng 11/2026 thay vì tháng 10/2026", "tháng 11/2026", (date(2026, 11, 1), date(2026, 12, 1))),
        # 2 kỳ đầy đủ mà giá trị LLM không trùng kỳ nào → hỏi lại.
        ("Đổi kỳ sang tháng 11/2026 thay vì tháng 10/2026", "2026-11-01", None),
    ],
)
async def test_period_with_two_full_periods_must_match_llm_value(guard, feedback, value, expected):
    built = await revise(guard, metric_plan(guard, PlannerIntent.RANK_METRIC), feedback, classifier(period=value))
    if expected is None:
        assert built.status == PlannerStatus.NEEDS_CLARIFICATION
    else:
        assert (built.plan.params.period_start, built.plan.params.period_end) == expected


@pytest.mark.parametrize(
    ("feedback", "value", "expected"),
    [
        ("Nâng ngưỡng lên 70%", "0.7", 0.7),
        ("Dùng ngưỡng 0.7 nhé", "70%", 0.7),
        ("Nâng ngưỡng lên 70%", "ngưỡng 70%", 0.7),
        ("Nâng ngưỡng lên 70%", "0.75", None),  # số không có trong góp ý → hỏi lại
    ],
)
async def test_low_ratio_grounded_by_normalized_value(guard, feedback, value, expected):
    plan = initial_plan(guard)  # baseline low_ratio 0.65
    llm = classifier(low_ratio=value)
    built = await revise(guard, plan, feedback, llm)
    assert llm.ainvoke.await_count == 1
    if expected is None:
        assert built.status == PlannerStatus.NEEDS_CLARIFICATION
    else:
        assert built.plan.params.low_ratio == expected


async def test_channel_action_keyword_search_excludes_email(guard):
    plan = metric_plan(guard, PlannerIntent.RANK_METRIC)
    llm = classifier(exclude_channels={"action": "add", "channels": ["email"]})
    built = await revise(guard, plan, "Bỏ email khỏi thống kê", llm)
    assert llm.ainvoke.await_count == 1
    assert built.status == PlannerStatus.READY, built.error
    assert built.plan.params.exclude_channels == ["email"]


@pytest.mark.parametrize(
    ("action", "status", "excluded"),
    [
        ("add", PlannerStatus.NEEDS_CLARIFICATION, None),  # LLM hiểu ngược phủ định → hỏi lại
        ("remove", PlannerStatus.READY, None),
    ],
)
async def test_negated_exclusion_is_not_read_as_exclude(guard, action, status, excluded):
    plan = metric_plan(guard, PlannerIntent.RANK_METRIC)
    plan.params.exclude_channels = ["email"]
    llm = classifier(exclude_channels={"action": action, "channels": ["email"]})
    built = await revise(guard, plan, "Không loại email nữa", llm)
    assert llm.ainvoke.await_count == 1
    assert built.status == status
    if status == PlannerStatus.READY:
        assert built.plan.params.exclude_channels == excluded


async def test_conflicting_channel_actions_ask_back(guard):
    # Một mệnh đề vừa "chỉ" vừa "bỏ" → mâu thuẫn.
    llm = classifier(channels=["Facebook"], exclude_channels={"action": "add", "channels": ["TikTok"]})
    built = await revise(guard, metric_plan(guard, PlannerIntent.RANK_METRIC), "Chỉ lấy Facebook bỏ TikTok", llm)
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION and built.plan is None


# ----- Code-review: tín hiệu trong góp ý quyết định kết quả cuối -----


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"period": "tháng 8/2026"}, PlannerStatus.NEEDS_CLARIFICATION),  # nhãn "kỳ gốc" nhưng LLM gán kỳ chính
        ({"compare_period": "tháng 8/2026"}, PlannerStatus.READY),
    ],
)
async def test_review1_compare_period_role_label_must_match_field(guard, changes, status):
    plan = initial_plan(guard, comparing=True)  # kỳ chính 10/2026, kỳ gốc 9/2026
    built = await revise(guard, plan, "Đổi kỳ gốc sang tháng 8/2026", classifier(**changes))
    assert built.status == status
    if status == PlannerStatus.READY:
        assert built.plan.params.compare_start == date(2026, 8, 1)
        assert built.plan.params.period_start == plan.params.period_start


async def test_review2_period_from_x_to_y_goes_to_llm_not_range(guard):
    plan = metric_plan(guard, PlannerIntent.QUERY_METRIC)  # baseline tháng 10/2026
    llm = classifier(period="tháng 11/2026")
    built = await revise(guard, plan, "Đổi từ tháng 10/2026 sang tháng 11/2026", llm)
    assert llm.ainvoke.await_count == 1  # không đi đường tắt gộp thành khoảng 10–11
    assert built.status == PlannerStatus.READY, built.error
    assert (built.plan.params.period_start, built.plan.params.period_end) == (date(2026, 11, 1), date(2026, 12, 1))


@pytest.mark.parametrize(
    ("plan_factory", "feedback", "changes", "expected"),
    [
        # Baseline gt 2, LLM chỉ trả value nhưng góp ý nói "dưới" → lt.
        (
            lambda guard: metric_plan(guard, PlannerIntent.FILTER_METRIC, "reported_roas", threshold=RATIO_THRESHOLD),
            "Giờ lấy mấy cái dưới 1.8 thôi", {"threshold": {"value": "1.8"}},
            {"metric": "reported_roas", "operator": "lt", "value": "1.8", "unit": "ratio"},
        ),
        # Baseline desc, LLM chỉ trả limit nhưng góp ý nói "thấp nhất" → asc.
        (
            lambda guard: metric_plan(guard, PlannerIntent.RANK_METRIC),
            "Lấy 5 chiến dịch chi thấp nhất", {"ranking": {"limit": "5"}},
            {"metric": "ad_spend", "limit": 5, "direction": "asc"},
        ),
    ],
)
async def test_review3_unreturned_operator_or_direction_follows_feedback(guard, plan_factory, feedback, changes, expected):
    built = await revise(guard, plan_factory(guard), feedback, classifier(**changes))
    assert built.status == PlannerStatus.READY, built.error
    assert built.plan.operations[-1].args == expected


@pytest.mark.parametrize(
    ("operator", "status"),
    [("gte", PlannerStatus.READY), ("gt", PlannerStatus.NEEDS_CLARIFICATION)],
)
async def test_review4_greater_or_equal_is_gte(guard, operator, status):
    plan = metric_plan(guard, PlannerIntent.FILTER_METRIC, "reported_roas", threshold=RATIO_THRESHOLD)
    llm = classifier(threshold={"operator": operator, "value": "1.8"})
    built = await revise(guard, plan, "Lấy mấy cái lớn hơn hoặc bằng 1.8", llm)
    assert built.status == status
    if status == PlannerStatus.READY:
        assert built.plan.operations[-1].args["operator"] == "gte"


@pytest.mark.parametrize(
    ("changes", "status", "direction"),
    [
        ({"limit": "10", "direction": "asc"}, PlannerStatus.NEEDS_CLARIFICATION, None),  # "ít nhất 10" không phải hướng
        ({"limit": "10"}, PlannerStatus.READY, "desc"),  # giữ hướng cũ
    ],
)
async def test_review7_at_least_n_is_quantity_not_direction(guard, changes, status, direction):
    plan = metric_plan(guard, PlannerIntent.RANK_METRIC)  # top 3 desc
    built = await revise(guard, plan, "Lấy ít nhất 10 chiến dịch", classifier(ranking=changes))
    assert built.status == status
    if direction:
        assert built.plan.operations[-1].args == {"metric": "ad_spend", "limit": 10, "direction": direction}


async def test_review8_low_ratio_not_grounded_by_period_number(guard):
    # LLM thêm nhầm low_ratio "1" lấy từ "tháng 1/2026"; góp ý không có từ tỷ lệ → hỏi lại.
    llm = classifier(period="tháng 1/2026", low_ratio="1")
    built = await revise(guard, initial_plan(guard), "Đổi sang tháng 1/2026 nhé", llm)
    assert llm.ainvoke.await_count == 1
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION and built.plan is None


# ----- Code-review: bớt hỏi lại thừa (#5, kỳ cũ → mới, #6) -----


async def test_period_after_last_sang_is_the_new_one(guard):
    # 2 kỳ đầy đủ, không phải khoảng: kỳ sau "sang" là kỳ mới; chuỗi LLM "2026-11-01" không được tin.
    plan = metric_plan(guard, PlannerIntent.RANK_METRIC)
    llm = classifier(period="2026-11-01")
    built = await revise(guard, plan, "Đổi từ tháng 10/2026 sang tháng 11/2026", llm)
    assert llm.ainvoke.await_count == 1
    assert built.status == PlannerStatus.READY, built.error
    assert (built.plan.params.period_start, built.plan.params.period_end) == (date(2026, 11, 1), date(2026, 12, 1))


async def test_review5_trend_range_via_llm(guard):
    plan = metric_plan(guard, PlannerIntent.TREND_ANALYSIS)  # baseline 8–10/2026
    llm = classifier(period="2026-07-01 to 2026-09-30")
    built = await revise(guard, plan, "Đổi khoảng sang tháng 7/2026 đến tháng 9/2026", llm)
    assert llm.ainvoke.await_count == 1  # "khoảng" không phải chữ đệm → đi LLM
    assert built.status == PlannerStatus.READY, built.error
    assert (built.plan.params.period_start, built.plan.params.period_end) == (date(2026, 7, 1), date(2026, 10, 1))
    assert built.plan.operations[-1].args["periods"] == ["2026-07", "2026-08", "2026-09"]


@pytest.mark.parametrize(
    ("action", "status"),
    [("remove", PlannerStatus.READY), ("add", PlannerStatus.NEEDS_CLARIFICATION)],
)
async def test_review6_stop_excluding_is_remove(guard, action, status):
    plan = metric_plan(guard, PlannerIntent.RANK_METRIC)
    plan.params.exclude_channels = ["tiktok"]
    llm = classifier(exclude_channels={"action": action, "channels": ["TikTok"]})
    built = await revise(guard, plan, "Bỏ loại trừ TikTok", llm)
    assert built.status == status
    if status == PlannerStatus.READY:
        assert built.plan.params.exclude_channels is None


async def test_review6_trailing_thoi_is_not_include(guard):
    plan = metric_plan(guard, PlannerIntent.RANK_METRIC)
    llm = classifier(exclude_channels={"action": "add", "channels": ["TikTok"]})
    built = await revise(guard, plan, "Loại TikTok thôi", llm)
    assert built.status == PlannerStatus.READY, built.error
    assert built.plan.params.exclude_channels == ["tiktok"]
    assert built.plan.params.channels is None


# ----- Guard cuối: LLM bỏ sót việc trong góp ý → không được READY -----


@pytest.mark.parametrize(
    ("plan_factory", "feedback", "changes"),
    [
        # Bỏ sót kỳ: LLM chỉ trả limit.
        (lambda guard: metric_plan(guard, PlannerIntent.RANK_METRIC), "Lấy top 5 tháng 11/2026",
         {"ranking": {"limit": "5"}}),
        # Bỏ sót threshold: LLM chỉ trả period.
        (lambda guard: metric_plan(guard, PlannerIntent.FILTER_METRIC, "reported_roas", threshold=RATIO_THRESHOLD),
         "Chỉ lấy dưới 1.8, kỳ chính 2026-11", {"period": "2026-11"}),
        # Bỏ sót low_ratio (UC03): LLM chỉ trả period.
        (initial_plan, "Đổi ngưỡng 80% và kỳ chính 2026-11", {"period": "2026-11"}),
        # Số lấy từ ngày tháng: LLM thêm limit "7" từ "tháng 7/2026".
        (lambda guard: metric_plan(guard, PlannerIntent.RANK_METRIC), "Đổi sang tháng 7/2026 nhé",
         {"period": "tháng 7/2026", "ranking": {"limit": "7"}}),
    ],
)
async def test_signal_guard_omitted_or_ungrounded_edit_asks_back(guard, plan_factory, feedback, changes):
    llm = classifier(**changes)
    built = await revise(guard, plan_factory(guard), feedback, llm)
    assert llm.ainvoke.await_count == 1
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION and built.plan is None
    assert not guard.mock_calls


async def test_signal_guard_unknown_channel_is_unsupported(guard):
    llm = classifier(period="2026-11")
    built = await revise(guard, metric_plan(guard, PlannerIntent.RANK_METRIC), "Chỉ lấy MySpace, kỳ chính 2026-11", llm)
    assert built.status == PlannerStatus.UNSUPPORTED and built.plan is None


@pytest.mark.parametrize(
    ("feedback", "named"),
    [
        ("Chỉ lấy Zalo", "Zalo"),
        ("Chỉ lấy Zalo, kỳ chính 2026-11", "Zalo"),  # không fast path nào được nuốt mất kênh
        ("Đổi kênh sang Instagram", "Instagram"),
        ("Bỏ kênh Shopee", "Shopee"),  # loại trừ cũng unsupported
        ("Chỉ lấy kênh X", "X"),
        ("Thêm yt và ig", "yt, ig"),
    ],
)
async def test_revise_unavailable_channel_is_unsupported(guard, feedback, named):
    llm = classifier(channels=["facebook"])  # LLM map nhầm sang kênh có dữ liệu
    built = await revise(guard, initial_plan(guard), feedback, llm)
    assert built.status == PlannerStatus.UNSUPPORTED and built.plan is None
    assert built.error.message == f"Chưa có dữ liệu kênh {named}. Dữ liệu hiện có: Facebook, Google, TikTok, Email."
    assert llm.ainvoke.await_count == 0
    assert not guard.mock_calls


@pytest.mark.parametrize("feedback", ["Chỉ lấy tt", "Bỏ tt", "Đổi sang TT, kỳ 2026-11"])
async def test_revise_bare_tt_asks_to_spell_out_tiktok(guard, feedback):
    llm = classifier(channels=["tiktok"])
    built = await revise(guard, initial_plan(guard), feedback, llm)
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION and built.plan is None
    assert '"TikTok"' in built.error.suggestions[0]
    assert llm.ainvoke.await_count == 0


@pytest.mark.parametrize("feedback", ["Đổi kỳ sang tháng 11/2026, x", "Chỉ lấy campaign X", "Chỉ lấy TikTok"])
def test_revise_wording_without_issue_passes_through(feedback):
    # "x" không có từ chỉ kênh ngay trước, hoặc kênh có dữ liệu → không chặn, Revise chạy như cũ.
    assert channel_wording_issue(feedback) is None


async def test_signal_guard_ignores_old_value_before_thanh(guard):
    # "từ 250 triệu" là giá trị cũ (trước "thành") → không phải tín hiệu; toán tử gte cũ được giữ.
    plan = metric_plan(
        guard, PlannerIntent.FILTER_METRIC,
        threshold=ThresholdParameters(operator="gte", value=Decimal("250000000"), unit="VND"),
    )
    llm = classifier(threshold={"value": "450tr"})
    built = await revise(guard, plan, "Đổi ngưỡng từ 250 triệu thành 450tr", llm)
    assert llm.ainvoke.await_count == 1
    assert built.status == PlannerStatus.READY, built.error
    assert built.plan.operations[-1].args == {"metric": "ad_spend", "operator": "gte", "value": "450000000", "unit": "VND"}


async def test_signal_guard_passes_when_llm_returns_both_edits(guard):
    plan = metric_plan(guard, PlannerIntent.RANK_METRIC)  # top 3 desc, tháng 10/2026
    llm = classifier(period="2026-11", ranking={"limit": "5"})
    built = await revise(guard, plan, "Lấy top 5 tháng 11/2026", llm)
    assert built.status == PlannerStatus.READY, built.error
    assert (built.plan.params.period_start, built.plan.params.period_end) == (date(2026, 11, 1), date(2026, 12, 1))
    assert built.plan.operations[-1].args == {"metric": "ad_spend", "limit": 5, "direction": "desc"}


# ----- Từ vựng miền dùng chung: guard Revise đọc được văn nói -----


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"period": "năm 2026", "exclude_channels": {"action": "add", "channels": ["Facebook"]}}, PlannerStatus.READY),
        # LLM bỏ sót kỳ "cả năm 2026" → guard đọc được kỳ năm → hỏi lại.
        ({"exclude_channels": {"action": "add", "channels": ["Facebook"]}}, PlannerStatus.NEEDS_CLARIFICATION),
    ],
)
async def test_vocab_whole_year_period(guard, changes, status):
    plan = metric_plan(guard, PlannerIntent.TREND_ANALYSIS)
    built = await revise(guard, plan, "Xem cả năm 2026, bỏ Facebook", classifier(**changes))
    assert built.status == status
    if status == PlannerStatus.READY:
        assert (built.plan.params.period_start, built.plan.params.period_end) == (date(2026, 1, 1), date(2027, 1, 1))
        assert len(built.plan.operations[-1].args["periods"]) == 12


@pytest.mark.parametrize(
    ("value", "status"),
    [("1 tỷ 2", PlannerStatus.READY), ("1 tỷ", PlannerStatus.NEEDS_CLARIFICATION)],  # "1 tỷ" lệch tín hiệu 1.2 tỷ
)
async def test_vocab_spoken_vnd_value(guard, value, status):
    plan = metric_plan(guard, PlannerIntent.FILTER_METRIC)  # gt 1 triệu VND
    llm = classifier(threshold={"operator": "gt", "value": value})
    built = await revise(guard, plan, "Lấy mấy cái trên 1 tỷ 2", llm)
    assert built.status == status
    if status == PlannerStatus.READY:
        assert built.plan.operations[-1].args["value"] == "1200000000"


@pytest.mark.parametrize(
    ("changes", "status"),
    [
        ({"exclude_channels": {"action": "add", "channels": ["fb"]}}, PlannerStatus.READY),
        ({"channels": ["Facebook"]}, PlannerStatus.NEEDS_CLARIFICATION),  # "bỏ fb" là loại, không phải chỉ lấy
    ],
)
async def test_vocab_channel_alias(guard, changes, status):
    plan = metric_plan(guard, PlannerIntent.RANK_METRIC)
    built = await revise(guard, plan, "Bỏ fb khỏi báo cáo nha", classifier(**changes))
    assert built.status == status
    if status == PlannerStatus.READY:
        assert built.plan.params.exclude_channels == ["facebook"]  # alias → tên trong catalog


@pytest.mark.parametrize(
    ("changes", "status"),
    [({"compare_period": "tháng 8/2026"}, PlannerStatus.READY), ({"period": "tháng 8/2026"}, PlannerStatus.NEEDS_CLARIFICATION)],
)
async def test_vocab_base_role_label(guard, changes, status):
    plan = initial_plan(guard, comparing=True)
    built = await revise(guard, plan, "Đổi mốc đối chiếu sang tháng 8/2026", classifier(**changes))
    assert built.status == status
    if status == PlannerStatus.READY:
        assert built.plan.params.compare_start == date(2026, 8, 1)


@pytest.mark.parametrize(("value", "status"), [("70%", PlannerStatus.READY), ("0.8", PlannerStatus.NEEDS_CLARIFICATION)])
async def test_vocab_low_ratio_label(guard, value, status):
    built = await revise(guard, initial_plan(guard), "Tiêu chí thấp 70% nha", classifier(low_ratio=value))
    assert built.status == status
    if status == PlannerStatus.READY:
        assert built.plan.params.low_ratio == 0.7


@pytest.mark.parametrize(("operator", "status"), [("lte", PlannerStatus.READY), ("lt", PlannerStatus.NEEDS_CLARIFICATION)])
async def test_vocab_inclusive_operator(guard, operator, status):
    plan = metric_plan(guard, PlannerIntent.FILTER_METRIC, "reported_roas", threshold=RATIO_THRESHOLD)
    llm = classifier(threshold={"operator": operator, "value": "1.8"})
    built = await revise(guard, plan, "Lấy mấy cái dưới 1.8, bằng 1.8 cũng lấy", llm)
    assert built.status == status
    if status == PlannerStatus.READY:
        assert built.plan.operations[-1].args["operator"] == "lte"


# ----- 6 ca văn nói: JSON LLM đúng phải ra READY (hoặc chặn có lý do thiết kế) -----


async def test_case1_inclusive_phrase_alone_makes_current_operator_inclusive(guard):
    plan = metric_plan(
        guard, PlannerIntent.FILTER_METRIC, "reported_roas",
        threshold=ThresholdParameters(operator="lt", value=Decimal("3"), unit="ratio"),
    )
    llm = classifier(threshold={"operator": "lte", "value": "3"})
    built = await revise(guard, plan, "ROAS đúng bằng 3 cũng phải xuất hiện trong kết quả nhé", llm)
    assert built.status == PlannerStatus.READY, built.error
    assert built.plan.operations[-1].args == {"metric": "reported_roas", "operator": "lte", "value": "3", "unit": "ratio"}


async def test_case2_keep_clause_before_nhung_does_not_hide_new_base(guard):
    plan = initial_plan(guard, comparing=True)  # kỳ chính T10, gốc T9
    llm = classifier(compare_period="2026-03")
    built = await revise(guard, plan, "Giữ tháng đang phân tích nhưng lấy tháng 3 năm 2026 làm mốc đối chiếu", llm)
    assert built.status == PlannerStatus.READY, built.error
    assert (built.plan.params.compare_start, built.plan.params.compare_end) == (date(2026, 3, 1), date(2026, 4, 1))
    assert built.plan.params.period_start == plan.params.period_start


async def test_case3_quarter_vs_month_comparison_is_unsupported_by_design(guard):
    # Revise đọc đúng kỳ chính Q4/2026, nhưng compare_period so 1 bucket với 1 bucket cùng grain (tháng):
    # quý 3 tháng không phải 1 kỳ tháng → plan builder trả unsupported (grain chỉ có week / month).
    plan = initial_plan(guard, comparing=True)
    feedback = "Thay kỳ chính bằng toàn bộ Q4/2026, baseline giữ nguyên"
    content = json.dumps({"status": "ready", "changes": {"period": "toàn bộ Q4/2026"}})
    baseline = _baseline_analysis(PlannerIntent.COMPARE_PERIOD, plan.operations[-1].args, plan)
    analysis = _apply_changes(content, feedback, baseline, comparing=True)
    assert analysis.status == PlannerStatus.READY
    assert (analysis.filters.period_start, analysis.filters.period_end) == (date(2026, 10, 1), date(2027, 1, 1))
    built = await revise(guard, plan, feedback, classifier(period="toàn bộ Q4/2026"))
    assert built.status == PlannerStatus.UNSUPPORTED and built.plan is None
    assert "kỳ riêng theo grain" in built.error.message


async def test_case4_low_ratio_and_spoken_exclusion_together(guard):
    llm = classifier(low_ratio="40%", exclude_channels={"action": "add", "channels": ["Email"]})
    built = await revise(
        guard, initial_plan(guard),
        "Siết tiêu chí thấp xuống 40%, phần email không cần xét vì team khác đang xử lý rồi", llm,
    )
    assert built.status == PlannerStatus.READY, built.error
    assert built.plan.params.low_ratio == 0.4
    assert built.plan.params.exclude_channels == ["email"]


async def test_case5_trend_whole_year_limited_to_two_channels(guard):
    plan = metric_plan(guard, PlannerIntent.TREND_ANALYSIS)  # T8–T10
    llm = classifier(period="2026", channels=["Facebook", "Google"])
    built = await revise(
        guard, plan, "Cho mình chuỗi số liệu xuyên suốt năm 2026 nhưng giới hạn ở hai nguồn Facebook và Google", llm,
    )
    assert built.status == PlannerStatus.READY, built.error
    assert (built.plan.params.period_start, built.plan.params.period_end) == (date(2026, 1, 1), date(2027, 1, 1))
    assert len(built.plan.operations[-1].args["periods"]) == 12
    assert built.plan.params.channels == ["facebook", "google"]


async def test_case6_unaccented_exclusion_with_alias(guard):
    plan = metric_plan(guard, PlannerIntent.QUERY_METRIC)
    llm = classifier(exclude_channels={"action": "add", "channels": ["gg ads"]})
    built = await revise(guard, plan, "ko tinh gg ads", llm)
    assert built.status == PlannerStatus.READY, built.error
    assert built.plan.params.exclude_channels == ["google"]


# ----- "năm YYYY" có từ bổ nghĩa: không bao giờ đọc thành cả năm -----


@pytest.mark.parametrize(
    ("feedback", "changes", "window"),
    [
        # LLM trả "2026" (cả năm) nhưng code đọc "nửa đầu năm 2026" = T1–T6.
        ("Xem cả nửa đầu năm 2026 thôi, ko tính google",
         {"period": "2026", "exclude_channels": {"action": "add", "channels": ["google"]}},
         (date(2026, 1, 1), date(2026, 7, 1))),
        ("Nửa cuối năm 2026 nhé", {"period": "2026"}, (date(2026, 7, 1), date(2027, 1, 1))),
        # "đầu năm 2026" chưa hiểu được → không phải kỳ → hỏi lại.
        ("Cho mình số đầu năm 2026", {"period": "2026"}, None),
    ],
)
async def test_modified_year_is_never_whole_year_in_revise(guard, feedback, changes, window):
    plan = metric_plan(guard, PlannerIntent.TREND_ANALYSIS)
    built = await revise(guard, plan, feedback, classifier(**changes))
    if window is None:
        assert built.status == PlannerStatus.NEEDS_CLARIFICATION and built.plan is None
        return
    assert built.status == PlannerStatus.READY, built.error
    assert (built.plan.params.period_start, built.plan.params.period_end) == window
    assert len(built.plan.operations[-1].args["periods"]) == 6


# ----- ReDoS: chữ đệm của đường tắt phải chạy tuyến tính -----


@pytest.mark.parametrize(
    ("path", "plan_factory", "feedback"),
    [
        (_period_fast_path, lambda guard: metric_plan(guard, PlannerIntent.RANK_METRIC), "Đổi kỳ sang 2026-09"),
        (_exclusion_fast_path, lambda guard: metric_plan(guard, PlannerIntent.RANK_METRIC), "Bỏ Facebook ra"),
        (_low_ratio_fast_path, initial_plan, "Ngưỡng 80%"),
        (_ranking_fast_path, lambda guard: metric_plan(guard, PlannerIntent.RANK_METRIC), "Lấy top 5"),
        (_threshold_fast_path, lambda guard: metric_plan(guard, PlannerIntent.FILTER_METRIC), "Ngưỡng 300 triệu"),
    ],
)
def test_fast_path_filler_is_linear_on_long_whitespace(guard, path, plan_factory, feedback):
    plan = plan_factory(guard)
    intent = next(intent for intent, rule in CAPABILITY_REGISTRY.items() if rule.operation == plan.operations[-1].op)
    baseline = _baseline_analysis(intent, plan.operations[-1].args, plan)
    assert path(feedback, baseline) is not None  # feedback hợp lệ đi được đường tắt
    padded = feedback + " \n" * 1000 + "x"  # 2000 ký tự khoảng trắng / xuống dòng + 1 chữ lạ
    started = time.perf_counter()
    assert path(padded, baseline) is None
    assert time.perf_counter() - started < 0.1


async def test_trend_revision_to_single_month_asks_back(guard):
    plan = metric_plan(guard, PlannerIntent.TREND_ANALYSIS)
    built = await revise(guard, plan, "Đổi kỳ sang 2026-09", classifier(period="2026-09"))
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION
    assert built.plan is None and not guard.mock_calls


async def test_filter_revision_metric_with_other_unit_is_unsupported(guard):
    plan = metric_plan(guard, PlannerIntent.FILTER_METRIC)
    built = await revise(guard, plan, "Đổi metric sang reported_roas", classifier(metric="reported_roas"))
    assert built.status == PlannerStatus.UNSUPPORTED
    assert built.plan is None and not guard.mock_calls


@pytest.mark.parametrize("intent", list(METRIC_INTENT_PARAMS))
async def test_metric_change_outside_compare_is_unsupported(guard, intent):
    # #85: chỉ compare_period được đổi metric; intent metric khác giữ metric cũ → UNSUPPORTED.
    plan = metric_plan(guard, intent)
    built = await revise(guard, plan, "Đổi metric sang attributed_revenue", classifier(metric="attributed_revenue"))
    assert built.status == PlannerStatus.UNSUPPORTED
    assert built.plan is None and not guard.mock_calls


@pytest.mark.parametrize(
    ("intent", "metric", "parameters"),
    [
        (PlannerIntent.QUERY_METRIC, "reconciled_roas", {"metric_scope": "total"}),
        (PlannerIntent.RANK_METRIC, "ad_spend", {"ranking": RankingParameters(limit=3, direction="desc")}),
        (PlannerIntent.FILTER_METRIC, "ad_spend", {"threshold": ThresholdParameters(operator="gte", value="20000000.25", unit="VND")}),
        (PlannerIntent.TREND_ANALYSIS, "reported_roas", {}),
    ],
)
@pytest.mark.parametrize("edit", ["period", "include", "exclude"])
async def test_revise_metric_capability_preserves_unedited_parameters(guard, intent, metric, parameters, edit):
    trending = intent == PlannerIntent.TREND_ANALYSIS
    start, end = (date(2026, 8, 1) if trending else date(2026, 10, 1)), date(2026, 11, 1)
    domains = [Domain.MARKETING, Domain.SALES] if metric == "reconciled_roas" else [Domain.MARKETING]
    analysis = PlannerAnalysis(
        status=PlannerStatus.READY, intent=intent, domains=domains, metrics=[metric],
        filters=AnalysisFilters(period_start=start, period_end=end, channels=["Meta"], exclude_channels=["google"]),
        trend_periods=trend_windows(start, end, "month", minimum=3, maximum=12) if trending else None,
        **parameters,
    )
    plan = build_query_plan(analysis, validator=guard, max_rows_scanned=100, revision=3).plan
    plan = type(plan).model_validate_json(plan.model_dump_json())
    original = plan.model_dump()
    expected_operations = plan.operations
    expected_periods = {query.period for query in plan.queries}
    if edit == "period":
        period = "01/07/2026 đến 30/09/2026" if trending else "2026-09"
        feedback, changes = f"Đổi kỳ sang {period}", {"period": period}
        delta = {"period_start": date(2026, 7 if trending else 9, 1), "period_end": date(2026, 10, 1)}
        expected_periods = {"2026-07", "2026-08", "2026-09"} if trending else {"2026-09"}
        if trending:
            operation = plan.operations[-1]
            expected_operations = [*plan.operations[:-1], operation.model_copy(
                update={"args": operation.args | {"periods": sorted(expected_periods)}}
            )]
    elif edit == "include":
        feedback, changes = "Chỉ lấy TikTok", {"channels": ["TikTok"]}
        delta = {"channels": ["tiktok"]}
    else:
        feedback = "Loại thêm TikTok"
        changes = {"exclude_channels": {"action": "add", "channels": ["TikTok"]}}
        delta = {"exclude_channels": ["google", "tiktok"]}

    llm = classifier(**changes)
    built = await revise(guard, plan, feedback, llm)
    assert built.status == PlannerStatus.READY
    assert built.plan.status == QueryPlanStatus.AWAITING_APPROVAL
    assert built.plan.revision == 4
    assert built.plan.metrics == plan.metrics
    assert built.plan.domains == plan.domains
    assert built.plan.operations == expected_operations
    assert built.plan.params.model_dump() == plan.params.model_dump() | delta
    assert {query.period for query in built.plan.queries} == expected_periods
    assert plan.model_dump() == original
    # #86: "Đổi kỳ sang ..." đi fast path bằng code, không gọi LLM; include / exclude vẫn qua LLM.
    assert llm.ainvoke.await_count == (0 if edit == "period" else 1)


# "top 4 ben Email": không có từ khóa phạm vi nên read_channel_scope bỏ qua; LLM bỏ luôn kênh từng ra READY sai.
@pytest.mark.parametrize("feedback", ["top 4 ben Email", "top 4 bên GG", "Lấy top 4 phía tiktok"])
async def test_mentioned_channel_dropped_by_llm_asks_back(guard, feedback):
    built = await revise(
        guard, metric_plan(guard, PlannerIntent.RANK_METRIC), feedback, classifier(ranking={"limit": "4"})
    )
    assert built.status == PlannerStatus.NEEDS_CLARIFICATION
    assert built.plan is None


async def test_nfd_feedback_takes_period_fast_path(guard):
    """Kiểm tra góp ý NFD "Đổi kỳ sang tháng 11/2026" vẫn đi fast path bằng code (không gọi LLM), đổi đúng kỳ."""
    from unicodedata import normalize

    llm = classifier()
    feedback = normalize("NFD", "Đổi kỳ sang tháng 11/2026")
    built = await revise(guard, metric_plan(guard, PlannerIntent.RANK_METRIC), feedback, llm)

    assert llm.ainvoke.await_count == 0
    assert built.status == PlannerStatus.READY, built.error
    assert (built.plan.params.period_start, built.plan.params.period_end) == (date(2026, 11, 1), date(2026, 12, 1))


# ----- Giới hạn #12 ở Gate 1 revise: kỳ mới ngoài dữ liệu seed (08–11/2026) → hỏi lại, không plan mới -----

COVERAGE_ASK_BACK = "Dữ liệu hiện có từ 08/2026 đến 11/2026 — chọn kỳ nằm trong khoảng này."


@pytest.mark.real_coverage
@pytest.mark.parametrize(
    ("make_plan", "feedback", "llm"),
    [
        pytest.param(initial_plan, "Đổi sang tháng 7/2026", classifier(period="tháng 7/2026"), id="uc03_7_2026"),
        pytest.param(initial_plan, "Đổi sang Q3/2026", classifier(period="Q3/2026"), id="uc03_Q3_lech_mot_phan"),
        # Kỳ chính 10/2026 giữ nguyên, chỉ kỳ đối chiếu ra ngoài coverage.
        pytest.param(lambda guard: initial_plan(guard, comparing=True), "Đổi kỳ đối chiếu sang 2026-07",
                     classifier(compare_period="2026-07"), id="compare_ky_doi_chieu_7_2026"),
        pytest.param(lambda guard: metric_plan(guard, PlannerIntent.TREND_ANALYSIS),
                     "Đổi kỳ từ tháng 7/2026 đến tháng 9/2026", unused_llm(), id="trend_7_den_9"),
    ],
)
async def test_revise_period_outside_coverage_asks_back(guard, make_plan, feedback, llm):
    """Kiểm tra revise đổi kỳ (chính hoặc đối chiếu, mọi intent) có tháng ngoài 08–11/2026 → hỏi lại, không plan mới."""
    plan = make_plan(guard)

    built = await revise(guard, plan, feedback, llm)

    assert built.status == built.error.code == PlannerStatus.NEEDS_CLARIFICATION
    assert built.error.suggestions == [COVERAGE_ASK_BACK]
    assert built.plan is None
    assert not built.bindings
    assert not guard.mock_calls  # không validate / ước lượng SQL cho plan ngoài coverage


@pytest.mark.real_coverage
async def test_revise_period_inside_coverage_stays_ready(guard):
    """Đối chứng: revise đổi sang 9/2026 (trong coverage) → plan mới như cũ."""
    plan = initial_plan(guard)

    built = await revise(guard, plan, "Đổi sang tháng 9/2026", unused_llm())

    assert built.status == PlannerStatus.READY
    assert (built.plan.params.period_start, built.plan.params.period_end) == (date(2026, 9, 1), date(2026, 10, 1))
