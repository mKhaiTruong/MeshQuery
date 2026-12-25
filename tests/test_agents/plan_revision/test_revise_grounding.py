"""Revise plan: grounding theo giá trị chuẩn hóa, tín hiệu trong góp ý, bớt hỏi lại thừa, guard cuối khi LLM bỏ sót."""

from datetime import date
from decimal import Decimal

import pytest

from src.agents.capability_parameters import ThresholdParameters
from src.agents.planner import (
    channel_wording_issue,
)
from src.agents.query_registry import PlannerIntent
from src.models.schemas import PlannerStatus
from tests.test_agents.plan_revision.support import RATIO_THRESHOLD, classifier, initial_plan, metric_plan, revise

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
    built = await revise(guard, initial_plan(guard), "Đổi sang tháng 1/2026 như sếp dặn", llm)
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
        (lambda guard: metric_plan(guard, PlannerIntent.RANK_METRIC), "Đổi sang tháng 7/2026 như sếp dặn",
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
