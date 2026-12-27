"""Ranges with a year at both ends ("tháng 8/2026 đến tháng 10/2026") and questions asked in weeks.

The LLM is a stub that already chose the right intent: these tests are about the period, the grain and the plan the
code makes of it. Before 2026-12-25 a range with a hole in the middle was asked back, and every weekly question of the
Manager screen (which sends no grain, so "month") was too.
"""

import json
from datetime import date
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents.plan_builder import QueryValidator, _period_label, build_query_plan
from src.agents.planner import PlannerTicket, analyze_ticket
from src.agents.planner_periods import (
    asks_in_weeks,
    latest_periods,
    range_intent,
    resolve_periods,
    resolve_trend_range,
    trend_range_hint,
)
from src.agents.query_registry import METRIC_REGISTRY
from src.models.report_context import AskedRange
from src.models.schemas import PlannerStatus

LABELS = {"ad_spend": "chi phí quảng cáo", "reconciled_revenue": "doanh thu đối soát"}
AUG_TO_OCT = (date(2026, 8, 1), date(2026, 11, 1))
W36_TO_W38 = (date(2026, 8, 31), date(2026, 9, 21))


async def ask(question, intent="query_metric", metric="ad_spend", grain="month", **extra):
    """Run the Planner on a ticket as the Manager screen sends it (grain "month")."""
    plan = {
        "status": "ready", "intent": intent, "metrics": [metric], "domains": sorted(METRIC_REGISTRY[metric].domains),
        "filters": {"grain": grain}, "suggestions": [], **extra,
    }
    verdict = {"verdict": "match", "metric": metric, "quote": LABELS[metric]}

    def answer(messages, *_, **__):
        return AIMessage(content=json.dumps(verdict if "verdict" in str(messages) else plan))

    llm = Mock(ainvoke=AsyncMock(side_effect=answer))
    return (await analyze_ticket(PlannerTicket(question=question, grain=grain), llm=llm)).analysis


def build(analysis):
    validator = Mock(spec=QueryValidator)
    validator.estimate_rows.return_value = 1
    return build_query_plan(analysis, validator=validator, max_rows_scanned=100)


@pytest.mark.parametrize("words", [
    "tháng 8/2026 đến tháng 10/2026",
    "từ tháng 8/2026 đến hết tháng 10/2026",
    "từ tháng 8/2026 cho tới hết tháng 10/2026",
    "T8/2026 - T10/2026",
    "2026-08 đến 2026-10",
    "tháng 8/2026 den het tháng 10/2026",
])
def test_range_with_both_years_takes_the_months_in_between(words):
    """Cả đoạn, gồm tháng 9 ở giữa; trước đây "hai kỳ rời nhau" → hỏi lại."""
    assert resolve_periods(PlannerTicket(question=f"Tổng chi phí quảng cáo {words}"), False) == (AUG_TO_OCT, None)
    assert range_intent(PlannerTicket(question=f"Tổng chi phí quảng cáo {words}")) == "query_metric"


@pytest.mark.parametrize("question", [
    "Tổng chi phí tháng 8/2026 và tháng 10/2026",  # 2 tháng rời: không cộng lén tháng 9
    "Tổng chi phí tháng 10/2026 đến tháng 8/2026",  # ngược
    "Tổng chi phí tháng 8/2026 đến tháng 9/2026 và tháng 11/2026",
    "Chi phí từ tháng 8/2026 đến tháng 10/2026 tăng bao nhiêu",  # hỏi thay đổi: tổng là số sai
    "Chi phí từ tháng 8/2026 đến tháng 10/2026 tang bao nhieu",
    "Chi phí từ tháng 8/2026 đến tháng 10/2026 thay đổi bao nhiêu",
    "Chi phí từ tháng 8/2026 đến tháng 10/2026 chênh bao nhiêu",
])
def test_not_a_range_is_still_asked_back(question):
    with pytest.raises(ValueError, match="non_contiguous_periods"):
        resolve_periods(PlannerTicket(question=question), False)


def test_comparison_keeps_reading_two_months():
    """"so sánh … từ tháng 8/2026 đến tháng 10/2026" = 2 kỳ, không thành một khoảng."""
    ticket = PlannerTicket(question="So sánh chi phí từ tháng 8/2026 đến tháng 10/2026")
    assert resolve_periods(ticket, True) == ((date(2026, 10, 1), date(2026, 11, 1)), (date(2026, 8, 1), date(2026, 9, 1)))


def test_trend_reads_until_the_end_of_the_last_month():
    ticket = PlannerTicket(question="Xu hướng chi phí từ tháng 8/2026 đến hết tháng 10/2026")
    assert resolve_trend_range(ticket) == AUG_TO_OCT


@pytest.mark.parametrize("intent", ["query_metric", "trend_analysis", "compare_period"])
async def test_total_over_a_range_is_one_sum_whatever_the_llm_picks(intent):
    analysis = await ask("Tổng chi phí quảng cáo từ tháng 8/2026 đến tháng 10/2026", intent)
    assert (analysis.status, analysis.intent) == (PlannerStatus.READY, "query_metric")
    plan = build(analysis).plan
    assert [query.period for query in plan.queries] == ["2026-08", "2026-09", "2026-10"]
    assert plan.operations[-1].args["period"] == "08–10/2026"


@pytest.mark.parametrize(("question", "weeks"), [
    ("doanh thu tuần 40/2026", True),
    ("so sánh tuần 40/2026 với tuần 41/2026", True),
    ("chi phí 2026-W40", True),
    ("chi phí theo từng tuần trong tháng 10/2026", True),
    ("chi phi moi tuan trong thang 10/2026", True),
    ("doanh thu tháng 10/2026", False),
    ("doanh thu tháng 10/2026, tuần 40/2026", False),  # 2 loại kỳ: để đường cũ hỏi lại
    ("doanh thu bao nhiêu", False),
])
def test_question_says_whether_it_talks_in_weeks(question, weeks):
    assert asks_in_weeks(question) is weeks


async def test_one_week_is_answered_on_a_month_ticket():
    analysis = await ask("doanh thu đối soát tuần 40/2026", metric="reconciled_revenue")
    assert (analysis.status, analysis.filters.grain) == (PlannerStatus.READY, "week")
    assert [query.period for query in build(analysis).plan.queries] == ["2026-W40"]


async def test_two_weeks_are_compared_on_a_month_ticket():
    analysis = await ask("so sánh chi phí quảng cáo tuần 40/2026 với tuần 41/2026", "compare_period")
    assert [query.period for query in build(analysis).plan.queries] == ["2026-W41", "2026-W40"]


async def test_weeks_in_a_range_are_added_up():
    analysis = await ask("tổng doanh thu đối soát tuần 36/2026 đến tuần 38/2026", metric="reconciled_revenue")
    assert (analysis.filters.period_start, analysis.filters.period_end) == W36_TO_W38
    plan = build(analysis).plan
    assert [query.period for query in plan.queries] == ["2026-W36", "2026-W37", "2026-W38"]
    assert plan.operations[-1].args["period"] == "W36–W38/2026"


async def test_more_weeks_than_a_plan_holds_are_refused_in_weeks():
    result = build(await ask("tổng doanh thu đối soát tuần 32/2026 đến tuần 45/2026", metric="reconciled_revenue"))
    assert (result.status, result.error.message) == (PlannerStatus.UNSUPPORTED, "Khoảng cộng dồn tối đa 12 tuần.")


async def test_weekly_trend_over_months_is_never_drawn_by_month():
    """Trước đây "theo tuần từ tháng 8 đến tháng 11" ra 4 cột tháng mà không báo gì."""
    analysis = await ask("xu hướng chi phí quảng cáo theo tuần từ tháng 8 đến tháng 11/2026", "trend_analysis")
    assert analysis.filters.grain == "week"


@pytest.mark.parametrize(("question", "sent"), [
    ("chi phí quảng cáo tuần 40/2026", "week"), ("xu hướng chi phí quảng cáo theo tuần từ tháng 8 đến tháng 11/2026", "week"),
    ("chi phí quảng cáo tháng 10/2026", "month"),
])
async def test_the_llm_is_told_the_grain_of_the_words(question, sent):
    """Trước đây LLM nhận "theo tuần" + grain "month" và hỏi lại "yêu cầu mâu thuẫn về grain"."""
    llm = Mock(ainvoke=AsyncMock(return_value=AIMessage(content='{"status": "unsupported"}')))
    await analyze_ticket(PlannerTicket(question=question, grain="month"), llm=llm)
    payload = json.loads(llm.ainvoke.await_args_list[0].args[0][-1].content)
    assert (payload.get("ticket") or payload)["grain"] == sent


# ----- Khoảng dài hơn trần 12 kỳ: trả 12 kỳ gần nhất + nói rõ phần bị cắt (Khuê 2026-12-21, human ladder Q10) -----


@pytest.mark.parametrize(("words", "asked"), [
    ("từ tháng 8 đến tháng 11/2026", (date(2026, 8, 1), date(2026, 12, 1))),
    ("từ tuần 32/2026 đến tuần 48/2026", (date(2026, 8, 3), date(2026, 11, 30))),
])
@pytest.mark.parametrize("extra", [{}, {"trend_periods": [["2026-08-03", "2026-08-10"], ["2026-08-10", "2026-08-17"]]}])  # LLM tự điền sai
async def test_a_trend_over_the_cap_keeps_the_latest_weeks_and_says_so(words, asked, extra):
    analysis = await ask(f"xu hướng chi phí quảng cáo theo tuần {words}", "trend_analysis", **extra)
    assert analysis.status == PlannerStatus.READY
    assert (analysis.filters.period_start, analysis.filters.period_end) == (date(2026, 9, 7), date(2026, 11, 30))
    plan = build(analysis).plan
    assert [query.period for query in plan.queries] == [f"2026-W{week}" for week in range(37, 49)]
    assert plan.asked_range == AskedRange(start=asked[0], end=asked[1], grain="week", periods=17, kept=12)


async def test_a_range_that_fits_is_not_marked_as_cut():
    plan = build(await ask("xu hướng chi phí quảng cáo từ tuần 37/2026 đến tuần 48/2026", "trend_analysis")).plan
    assert plan.asked_range is None
    assert "asked_range" not in plan.model_dump()


def test_latest_periods_edges():
    assert latest_periods((date(2026, 9, 7), date(2026, 11, 30)), "week", 12) is None  # vừa đúng 12
    assert latest_periods((date(2026, 10, 1), date(2026, 10, 3)), "week", 12) is None  # không có tuần trọn nào
    assert latest_periods((date(2025, 1, 15), date(2026, 12, 1)), "month", 12) is None  # tháng lẻ đầu: hỏi lại như cũ
    kept, asked = latest_periods((date(2025, 11, 1), date(2027, 1, 1)), "month", 12)
    assert (kept[0], kept[-1]) == ((date(2026, 1, 1), date(2026, 2, 1)), (date(2026, 12, 1), date(2027, 1, 1)))
    assert (asked.periods, asked.kept) == (14, 12)


def test_trend_hint_only_offers_whole_weeks_inside_the_range():
    october = (date(2026, 10, 1), date(2026, 11, 1))
    assert trend_range_hint(october, "week").endswith("ví dụ tuần 41/2026 đến tuần 43/2026.")
    assert trend_range_hint((date(2026, 10, 1), date(2026, 10, 20)), "week").endswith("liên tiếp.")
    assert trend_range_hint(october, "month") == "Ghi rõ khoảng từ 3 đến 12 tháng đầy đủ, liên tiếp."


@pytest.mark.parametrize(("start", "end", "label"), [
    (date(2026, 8, 31), date(2026, 9, 21), "W36–W38/2026"),
    (date(2026, 12, 21), date(2027, 1, 18), "W52/2026–W02/2027"),
    (date(2026, 9, 1), date(2026, 9, 21), None),  # không bắt đầu từ thứ Hai
])
def test_label_of_a_span_of_weeks(start, end, label):
    assert _period_label(start, end, "week") == label


# ----- Khoảng trơn: chỉ số + "X đến Y", không chữ nào khác (eval/weeks W02, W13, W14) -----


@pytest.mark.parametrize(("question", "metric", "period"), [
    ("doanh thu đối soát tuần 36/2026 đến tuần 38/2026", "reconciled_revenue", W36_TO_W38),
    ("dt đối soát t8 -> t10/2026", "reconciled_revenue", AUG_TO_OCT),
    ("cho mình xem chi phi qc từ tháng 8 tới hết tháng 10/2026 nhé", "ad_spend", AUG_TO_OCT),
    # "chi phí" trơn = chi phí quảng cáo
    ("chi phí từ tháng 8 đến tháng 10/2026", "ad_spend", AUG_TO_OCT),
    # kỳ tương đối + nút đã bấm (poc/2026-12-27-recent-months-total)
    ("chi phí quảng cáo 3 tháng gần nhất\nTháng 8/2026 đến tháng 10/2026", "ad_spend", AUG_TO_OCT),
    ("doanh thu đối soát 3 tháng gần đây\nTháng 8/2026 đến tháng 10/2026", "reconciled_revenue", AUG_TO_OCT),
    ("TikTok chi bao nhiêu trong 3 tháng qua\nTháng 8/2026 đến tháng 10/2026", "ad_spend", AUG_TO_OCT),
])
@pytest.mark.parametrize("intent", ["query_metric", "trend_analysis", "compare_period"])
async def test_a_bare_range_gives_every_period_whatever_the_llm_picks(question, metric, period, intent):
    analysis = await ask(question, intent, metric)
    assert (analysis.status, analysis.intent, analysis.metric_scope) == (PlannerStatus.READY, "trend_analysis", None)
    assert (analysis.filters.period_start, analysis.filters.period_end) == period
    assert len(analysis.trend_periods) == 3
    assert build(analysis).plan.operations[-1].op == "trend_analysis"


@pytest.mark.parametrize(("question", "intent", "periods"), [
    ("chi phí từ t8 -> t10 2026", "trend_analysis", 3),  # đúng cách Khuê gõ
    ("chi phí t9=>t10/2026", "trend_analysis", 2),
    ("chi phí quảng cáo 2 tháng gần đây\nTháng 10/2026 đến tháng 11/2026", "trend_analysis", 2),
    ("tổng chi phí quảng cáo từ t8 -> t10 2026", "query_metric", None),  # nói rõ muốn 1 số
    ("chi phí quảng cáo tuần 33/2026 đến tuần 47/2026", "trend_analysis", 12),  # 15 tuần: 12 tuần gần nhất, báo cáo nói phần bị cắt
    ("chi phí quảng cáo theo từng kênh tháng 8/2026 đến tháng 10/2026", "query_metric", None),  # đã nói cách tách
])
async def test_when_a_range_is_listed_and_when_it_is_one_sum(question, intent, periods):
    analysis = await ask(question, "compare_period")
    assert (analysis.status, analysis.intent) == (PlannerStatus.READY, intent), analysis.suggestions
    assert (analysis.trend_periods and len(analysis.trend_periods)) == periods
    plan = build(analysis).plan  # 2 kỳ từng làm app sập ở đây (lược đồ plan đòi ít nhất 3)
    assert periods is None or len(plan.operations[-1].args["periods"]) == periods


def test_two_channels_joined_by_and_are_not_two_questions():
    assert range_intent(PlannerTicket(question="chi phí Google và Facebook tháng 10/2026 đến tháng 11/2026")) == "trend_analysis"
    assert range_intent(PlannerTicket(question="chi phí và doanh thu đối soát tháng 10/2026 đến tháng 11/2026")) is None


async def test_a_trend_still_needs_three_periods():
    analysis = await ask("xu hướng chi phí quảng cáo tháng 10/2026 đến tháng 11/2026", "trend_analysis")
    assert (analysis.status, analysis.suggestions) == (PlannerStatus.NEEDS_CLARIFICATION, ["Ghi rõ khoảng từ 3 đến 12 tháng đầy đủ, liên tiếp."])


@pytest.mark.parametrize("question", [
    "theo dõi chi phí quảng cáo tuần 40/2026 đến tuần 43/2026",
    "diễn biến chi phí quảng cáo tháng 8/2026 đến tháng 10/2026",
    "chi phí quảng cáo tháng 8/2026 đến tháng 10/2026 ra sao",
    "ROAS đối soát tháng 8/2026 đến tháng 10/2026",  # tỉ lệ, không cộng dồn được
    "doanh thu quy gán và chi phí quảng cáo tháng 8/2026 đến tháng 10/2026",
    "chi phí quảng cáo tháng 8/2026 và tháng 10/2026",
    "xu hướng chi phí 3 tháng gần nhất\nTháng 8/2026 đến tháng 10/2026",
    "diễn biến chi phí 3 tháng gần nhất\nTháng 8/2026 đến tháng 10/2026",
    "chi phí từng tháng trong 3 tháng gần nhất\nTháng 8/2026 đến tháng 10/2026",
    "so sánh chi phí 3 tháng gần nhất\nTháng 8/2026 đến tháng 10/2026",
    "chi phí 3 tháng gần nhất ra sao\nTháng 8/2026 đến tháng 10/2026",
    "chi phí nhân sự 3 tháng gần nhất\nTháng 8/2026 đến tháng 10/2026",
    "chi tiết chi phí 3 tháng gần nhất\nTháng 8/2026 đến tháng 10/2026",
    "chỉ tiêu 3 tháng gần nhất\nTháng 8/2026 đến tháng 10/2026",
    "ROAS báo cáo 3 tháng gần nhất\nTháng 8/2026 đến tháng 10/2026",
    "doanh thu 3 tháng gần nhất\nTháng 8/2026 đến tháng 10/2026",
])
def test_any_other_word_leaves_the_llm_reading_alone(question):
    assert range_intent(PlannerTicket(question=question)) is None


def test_total_over_months_with_the_year_only_at_the_end():
    """Trước đây "tổng … t8-t10/2026" hỏi lại năm của tháng 8 dù năm đã ghi ở cuối."""
    assert resolve_periods(PlannerTicket(question="tổng doanh thu đối soát tháng 8 đến tháng 10/2026"), comparing=False) == (AUG_TO_OCT, None)


def test_eval_dataset_is_fresh_and_loads():
    from eval.run_ticket_semantics import load_cases
    from eval.weeks import build_dataset

    assert build_dataset.OUT.read_text(encoding="utf-8") == build_dataset.build(), "Chạy lại: python eval/weeks/build_dataset.py"
    assert len(load_cases(build_dataset.OUT)) == 15
