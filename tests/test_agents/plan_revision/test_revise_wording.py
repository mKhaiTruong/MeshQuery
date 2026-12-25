"""Revise plan: văn nói (từ vựng miền), 'năm YYYY', ReDoS đường tắt, kỳ ngoài dữ liệu seed (#12)."""

import json
import time
from datetime import date
from decimal import Decimal

import pytest

from src.agents.capability_parameters import RankingParameters, ThresholdParameters, trend_windows
from src.agents.capability_registry import CAPABILITY_REGISTRY
from src.agents.plan_builder import build_query_plan
from src.agents.plan_revision import (
    _apply_changes,
    _baseline_analysis,
    _exclusion_fast_path,
    _low_ratio_fast_path,
    _period_fast_path,
    _ranking_fast_path,
    _threshold_fast_path,
)
from src.agents.planner import (
    AnalysisFilters,
    PlannerAnalysis,
)
from src.agents.query_registry import Domain, PlannerIntent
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
    assert "chưa gộp được nhiều tháng" in built.error.message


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
        feedback = "Loại thêm TikTok như sếp dặn"  # chỉ "Loại thêm TikTok" thì code tự làm, không qua AI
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
