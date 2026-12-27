"""Revise plan: 4 intent metric giữ ranking / ngưỡng / scope (#82), đường tắt đổi kỳ không gọi LLM."""

import json
from datetime import date
from decimal import Decimal

import pytest

from src.agents.capability_parameters import RankingParameters, ThresholdParameters
from src.agents.query_registry import PlannerIntent
from src.models.schemas import PlannerStatus, QueryPlanStatus
from tests.test_agents.plan_revision.support import (
    METRIC_INTENT_PARAMS,
    RATIO_THRESHOLD,
    classifier,
    initial_plan,
    metric_plan,
    revise,
    unused_llm,
)

# Issue #82 P1: 4 intent metric phải giữ ranking / ngưỡng / scope khi Revise (Enrichment, Not Replacement).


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


@pytest.mark.parametrize(("feedback", "grain", "periods", "span"), [
    ("Đổi kỳ sang tháng 8/2026 đến hết tháng 10/2026", "month", ["2026-08", "2026-09", "2026-10"], "08–10/2026"),
    ("Đổi sang tuần 40/2026", "week", ["2026-W40"], None),
    ("Đổi sang tuần 36/2026 đến tuần 38/2026", "week", ["2026-W36", "2026-W37", "2026-W38"], "W36–W38/2026"),
])
async def test_period_fast_path_reads_ranges_and_switches_between_months_and_weeks(guard, feedback, grain, periods, span):
    llm = unused_llm()
    built = await revise(guard, metric_plan(guard, PlannerIntent.QUERY_METRIC), feedback, llm)
    llm.ainvoke.assert_not_awaited()
    assert built.plan.params.grain == grain
    assert [query.period for query in built.plan.queries] == periods
    assert built.plan.operations[-1].args.get("period") == span
    back = await revise(guard, built.plan, "Đổi sang tháng 9/2026", llm, revision=5)
    assert (back.plan.params.grain, [query.period for query in back.plan.queries]) == ("month", ["2026-09"])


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


@pytest.mark.parametrize(("feedback", "changes"), [
    ("Đổi kỳ sang 2026-09", {"period": "2026-09"}),
    ("Loại thêm Facebook", {"exclude_channels": {"action": "add", "channels": ["Facebook"]}}),
])
async def test_a_plan_per_channel_stays_per_channel(guard, feedback, changes):
    plan = metric_plan(guard, PlannerIntent.QUERY_METRIC, metric_scope="channel")
    built = await revise(guard, plan, feedback, classifier(**changes))
    assert built.status == PlannerStatus.READY, built.error
    assert built.plan.operations[-1].args == {"metric": "ad_spend", "scope": "channel"} == plan.operations[-1].args
    assert "theo kênh" in built.plan.summary
