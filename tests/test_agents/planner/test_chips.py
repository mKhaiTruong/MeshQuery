"""Planner: chip làm rõ mang giá trị (#133) + vòng lặp chip 'Dùng …'."""

from datetime import date

import pytest

from src.agents import planner, planner_metrics, planner_periods
from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.planner import (
    PlannerTicket,
    analyze_ticket,
    resolve_periods,
)
from src.agents.query_registry import DataCoverage, Domain
from tests.test_agents.planner.support import LLM_ASKS_PERIOD, llm_asks, provider

# ----- Vòng lặp chip "Dùng …": dòng làm rõ đã nêu nhãn → "ROAS" / "doanh thu" trơn ở dòng 1 coi như đã rõ -----


def _query_metric_client(metric, domains):
    """Return an LLM stub that answers query_metric for ``metric`` and a matching verifier verdict.

    Args:
        metric: Metric name the classifier picks, e.g. "reported_roas".
        domains: Domains of that metric.

    Returns:
        A Mock whose ``ainvoke`` yields the classifier then the verifier reply.
    """
    return provider(
        {"status": "ready", "intent": "query_metric", "domains": domains, "metrics": [metric], "filters": {}},
        {"verdict": "match", "metric": metric, "quote": "ROAS"},
    )


async def test_metric_chip_click_no_longer_loops():
    # Kiểm tra luồng thật 2 lượt: câu "ROAS" trơn → 2 chip "Dùng …"; ghép chip vào câu như ticket_service → ready.
    question = "ROAS tháng 9/2026 bao nhiêu"
    first = await analyze_ticket(PlannerTicket(question=question), llm=_query_metric_client("reported_roas", ["marketing"]))
    assert first.analysis.status == "needs_clarification"
    assert "Dùng ROAS báo cáo." in first.analysis.suggestions

    clarified = "\n".join([question, "Dùng ROAS báo cáo."])
    second = await analyze_ticket(PlannerTicket(question=clarified), llm=_query_metric_client("reported_roas", ["marketing"]))

    assert second.analysis.status == "ready", second.analysis.suggestions
    assert (second.analysis.intent, second.analysis.metrics) == ("query_metric", ["reported_roas"])


@pytest.mark.parametrize(
    ("question", "metric", "domains"),
    [
        pytest.param("ROAS tháng 9/2026 bao nhiêu\nDùng ROAS đối soát.", "reconciled_roas", ["marketing", "sales"],
                     id="roas_reconciled_chip"),
        pytest.param("Doanh thu tháng 9/2026\nDùng doanh thu đối soát.", "reconciled_revenue", ["sales"],
                     id="revenue_family"),
        # Câu làm rõ tự gõ (không phải chip) nhưng nêu đúng nhãn cũng được
        pytest.param("ROAS tháng 9/2026 bao nhiêu\nlấy roas báo cáo nhé", "reported_roas", ["marketing"],
                     id="free_text_clarification"),
    ],
)
async def test_clarification_line_settles_bare_family_word(question, metric, domains):
    # Kiểm tra dòng làm rõ nêu đúng nhãn metric LLM chọn → từ trơn cùng họ ở dòng 1 không làm hỏi lại nữa.
    run = await analyze_ticket(PlannerTicket(question=question), llm=_query_metric_client(metric, domains))

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.metrics == [metric]


@pytest.mark.parametrize(
    ("question", "metric", "domains"),
    [
        # Câu 1 dòng: giữ nguyên hành vi cũ (hỏi lại)
        pytest.param("ROAS tháng 9/2026 bao nhiêu", "reported_roas", ["marketing"], id="one_line"),
        # Dòng làm rõ chọn ROAS báo cáo nhưng LLM lại trả ROAS đối soát → không khớp, hỏi lại
        pytest.param("ROAS tháng 9/2026 bao nhiêu\nDùng ROAS báo cáo.", "reconciled_roas", ["marketing", "sales"],
                     id="chip_disagrees_with_llm"),
        # Dòng làm rõ không nêu nhãn nào → chưa rõ
        pytest.param("ROAS tháng 9/2026 bao nhiêu\ntháng 9/2026", "reported_roas", ["marketing"],
                     id="clarification_without_label"),
        # Câu nêu thêm metric khác ngoài metric LLM chọn → vẫn hỏi lại như cũ
        pytest.param("ROAS báo cáo và chi phí quảng cáo tháng 9/2026\nDùng ROAS báo cáo.", "reported_roas",
                     ["marketing"], id="other_metric_named"),
    ],
)
async def test_clarification_does_not_settle_when_unsure(question, metric, domains):
    # Kiểm tra các trường hợp dòng làm rõ không đủ chắc → giữ hỏi lại, không đoán.
    run = await analyze_ticket(PlannerTicket(question=question), llm=_query_metric_client(metric, domains))

    assert run.analysis.status == "needs_clarification"


# ----- #133: chip mang giá trị khi thiếu slot / verifier bác -----

ALL_METRIC_CHIPS = [
    "Dùng chi phí quảng cáo.",
    "Dùng doanh thu quy gán quảng cáo.",
    "Dùng doanh thu đối soát.",
    "Dùng ROAS báo cáo.",
    "Dùng ROAS đối soát.",
]
LATEST_MONTH_CHIPS = ["Tháng 11/2026", "Tháng 10/2026", "Tháng 9/2026"]


async def test_missing_metric_gets_one_chip_per_metric_in_registry_order():
    """Kiểm tra câu không nêu chỉ số → chip mọi chỉ số query_metric nhận, theo thứ tự METRIC_REGISTRY."""
    run = await analyze_ticket(PlannerTicket(question="Tháng 10 thế nào?"), llm=provider(llm_asks()))

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions == ALL_METRIC_CHIPS


async def test_missing_metric_chips_stay_inside_knowledge_scope():
    """Kiểm tra RBAC: người chỉ xem marketing không thấy chip chỉ số của sales."""
    scope = RetrievalScope("manager", frozenset({Domain.MARKETING}))
    run = await analyze_ticket(
        PlannerTicket(question="Tháng 10 thế nào?"), llm=provider(llm_asks()), knowledge_scope=scope,
    )

    assert run.analysis.suggestions == ["Dùng chi phí quảng cáo.", "Dùng doanh thu quy gán quảng cáo.", "Dùng ROAS báo cáo."]


def test_metric_chips_are_capped(monkeypatch):
    """Kiểm tra chip chỉ số bị cắt ở _MAX_METRIC_CHIPS và bỏ metric trùng."""
    monkeypatch.setattr(planner_metrics, "_MAX_METRIC_CHIPS", 2)
    vocabulary = planner._metric_vocabulary(None)

    assert planner._metric_chips(["ad_spend", "ad_spend", *planner.METRIC_REGISTRY], vocabulary) == ALL_METRIC_CHIPS[:2]


@pytest.mark.parametrize(
    ("question", "metric"),
    [
        ("Chi phí quảng cáo là bao nhiêu?", "ad_spend"),
        ("ROAS bao nhiêu?\nDùng ROAS báo cáo.", "reported_roas"),  # lượt 2 sau chip chỉ số
    ],
)
@pytest.mark.real_coverage
async def test_missing_period_gets_latest_covered_months(question, metric):
    """Kiểm tra đủ chỉ số mà thiếu kỳ → chip 3 tháng mới nhất trong coverage, mới nhất trước."""
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(llm_asks(metric)))

    assert run.analysis.suggestions == LATEST_MONTH_CHIPS


async def test_period_chips_follow_catalog_coverage(monkeypatch):
    """Kiểm tra chip kỳ đọc từ coverage (không hard-code): coverage 03–06/2026 → 06, 05, 04."""
    coverage = {domain: DataCoverage(date(2026, 3, 1), date(2026, 6, 1)) for domain in Domain}
    monkeypatch.setattr(planner_periods, "data_coverage", lambda: coverage)

    run = await analyze_ticket(
        PlannerTicket(question="Chi phí quảng cáo là bao nhiêu?"), llm=provider(llm_asks("ad_spend")),
    )

    assert run.analysis.suggestions == ["Tháng 6/2026", "Tháng 5/2026", "Tháng 4/2026"]


@pytest.mark.real_coverage
async def test_month_without_year_gets_only_that_month():
    """Kiểm tra "Tháng 10" thiếu năm → chỉ chip đúng tháng 10 trong coverage, không đưa 3 tháng chung."""
    question = "Tháng 10 thế nào?\nDùng chi phí quảng cáo."
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(llm_asks("ad_spend")))

    assert run.analysis.suggestions == ["Tháng 10/2026"]


async def test_bare_roas_asks_metric_before_period():
    """Kiểm tra thiếu cả chỉ số lẫn kỳ → hỏi chỉ số trước (chip họ ROAS), chưa hỏi kỳ."""
    run = await analyze_ticket(PlannerTicket(question="ROAS bao nhiêu?"), llm=provider(LLM_ASKS_PERIOD))

    assert run.analysis.suggestions == ["Dùng ROAS đối soát.", "Dùng ROAS báo cáo."]


@pytest.mark.parametrize(
    ("question", "output"),
    [
        # So sánh thiếu kỳ đối chiếu: không phải slot của #133.
        ("So sánh chi phí quảng cáo tháng 10/2026 với tháng trước", llm_asks("ad_spend", "compare_period")),
        # Hai chỉ số: không biết hỏi slot nào.
        ("Chi phí quảng cáo và ROAS báo cáo là bao nhiêu?", LLM_ASKS_PERIOD),
        # Đã có kỳ: LLM hỏi điều khác (vd ngưỡng), giữ lời LLM.
        ("Chi phí quảng cáo tháng 10/2026 vượt ngưỡng chưa?", llm_asks("ad_spend")),
    ],
)
async def test_other_clarifications_keep_llm_suggestions(question, output):
    """Kiểm tra ca không thiếu đúng một slot query_metric → giữ nguyên suggestions của LLM."""
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(output))

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions == output["suggestions"]


async def test_metric_outside_knowledge_scope_gets_no_period_chips():
    """Kiểm tra RBAC: chỉ số ngoài scope của người hỏi → không gợi ý kỳ, giữ lời LLM."""
    scope = RetrievalScope("manager", frozenset({Domain.SALES}))
    run = await analyze_ticket(
        PlannerTicket(question="Chi phí quảng cáo là bao nhiêu?"),
        llm=provider(llm_asks("ad_spend")),
        knowledge_scope=scope,
    )

    assert run.analysis.suggestions == LLM_ASKS_PERIOD["suggestions"]


async def test_unsupported_and_unknown_channel_still_blocked():
    """Kiểm tra unsupported của LLM và kênh ngoài catalog không bị đổi thành chip."""
    run = await analyze_ticket(PlannerTicket(question="Tháng 10 thế nào?"), llm=provider({"status": "unsupported"}))
    assert run.analysis.status == "unsupported"

    question = "Chi phí quảng cáo kênh Instagram là bao nhiêu?"
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(llm_asks("ad_spend")))
    assert run.analysis.status == "unsupported"
    assert "Instagram" in run.analysis.unsupported_message


@pytest.mark.real_coverage
async def test_clicked_period_outside_coverage_still_asks_back():
    """Kiểm tra kỳ ngoài coverage (Manager tự gõ) vẫn bị lớp coverage hỏi lại như cũ."""
    question = "Chi phí quảng cáo là bao nhiêu?\nTháng 12/2026"
    output = {"status": "ready", "intent": "query_metric", "metrics": ["ad_spend"], "domains": ["marketing"]}
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(output))

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions[0].startswith("Dữ liệu hiện có từ 08/2026 đến 11/2026")


@pytest.mark.parametrize("line", ["Tháng 10/2026", "T10/2026", "tháng 10 năm 2026"])
def test_clarification_line_supplies_year_of_bare_month(line):
    """Kiểm tra dòng làm rõ nêu đúng tháng kèm năm → "tháng 10" trơn ở câu gốc có năm (chip hay tự gõ)."""
    ticket = PlannerTicket(question=f"Tháng 10 thế nào?\nDùng chi phí quảng cáo.\n{line}")

    assert resolve_periods(ticket, False) == ((date(2026, 10, 1), date(2026, 11, 1)), None)


@pytest.mark.parametrize("line", ["Tháng 9/2026", "Năm 2026"])
def test_clarification_line_with_other_month_or_only_year_still_misses_period(line):
    """Kiểm tra dòng làm rõ là tháng KHÁC hoặc chỉ có năm → vẫn thiếu kỳ, hỏi lại."""
    ticket = PlannerTicket(question=f"Tháng 10 thế nào?\n{line}")

    assert resolve_periods(ticket, False) == (None, None)


def test_one_line_bare_month_comparison_is_unchanged():
    # Hành vi có sẵn trước #133, test chỉ khóa không đổi, không khẳng định đúng.
    ticket = PlannerTicket(question="tháng 10 so với tháng 10/2025")

    assert resolve_periods(ticket, True) == ((date(2025, 10, 1), date(2025, 11, 1)), None)


@pytest.mark.parametrize(
    ("verdict", "verifier_metric", "expected"),
    [
        ("other_metric", "attributed_revenue", ["Dùng chi phí quảng cáo.", "Dùng doanh thu quy gán quảng cáo."]),
        ("other_metric", "ad_spend", ["Dùng chi phí quảng cáo."]),  # trùng metric Planner → 1 chip
        # ad_spend không thuộc họ nào → Planner rồi mọi metric còn lại, theo thứ tự definitions gửi verifier.
        ("unclear", None, [*ALL_METRIC_CHIPS[:3], "Dùng ROAS đối soát.", "Dùng ROAS báo cáo."]),
    ],
)
async def test_verifier_rejection_offers_metric_chips(verdict, verifier_metric, expected):
    """Kiểm tra verifier bác → chip Planner metric, kèm metric verifier hoặc các metric dễ nhầm."""
    output = {"status": "ready", "intent": "query_metric", "metrics": ["ad_spend"], "domains": ["marketing"]}
    verifier = {"verdict": verdict, "metric": verifier_metric, "quote": None}
    question = "Chi phí quảng cáo kênh Email tháng 10/2026"
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(output, verifier))

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions == expected


async def test_invalid_verifier_output_offers_planner_metric_and_confusables():
    """Kiểm tra verifier trả rác → như unclear: Planner metric rồi các metric cùng họ."""
    output = {"status": "ready", "intent": "query_metric", "metrics": ["reconciled_revenue"], "domains": ["sales"]}
    question = "Doanh thu đối soát tháng 10/2026"
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(output, "không phải JSON"))

    assert run.analysis.suggestions == ["Dùng doanh thu đối soát.", "Dùng doanh thu quy gán quảng cáo."]


@pytest.mark.parametrize(
    ("planner_metric", "expected"),
    [
        ("reconciled_revenue", ["Dùng doanh thu đối soát.", "Dùng doanh thu quy gán quảng cáo."]),
        (None, ["Xác nhận một chỉ số thực tế cần lấy trong kỳ."]),
    ],
)
def test_metric_clarification_falls_back_to_planner_metric(planner_metric, expected):
    """Kiểm tra từ mơ hồ không cho đủ 2 ứng viên → chip Planner metric + cùng họ; không có thì lời nhắc chung."""
    vocabulary = planner._metric_vocabulary(None)
    analysis = planner._metric_clarification(set(), vocabulary, planner.PlannerIntent.QUERY_METRIC, planner_metric)

    assert analysis.suggestions == expected


def _guess(metric):
    domains = ["marketing"] if metric in ("ad_spend", "attributed_revenue", "reported_roas") else ["sales"]
    return {
        "status": "ready", "intent": "query_metric", "domains": domains, "metrics": [metric], "metric_scope": "total",
        "filters": {"grain": "month", "period_start": "2026-10-01", "period_end": "2026-11-01"},
    }


@pytest.mark.parametrize(("question", "metric", "words"), [
    ("cần d.thu t10/2026", "attributed_revenue", "doanh thu"),
    ("dthu tháng 10/2026 bn", "reconciled_revenue", "doanh thu"),
    ("tiền về tháng 10/2026 được nhiêu", "reconciled_revenue", "doanh thu"),
    ("r.o.a.s tháng 10/2026", "reported_roas", "ROAS"),
])
async def test_llm_cannot_pick_between_two_kinds_without_a_trace_in_the_question(question, metric, words):
    # HO1 K80 "cần d.thu gg t9/2026." (2026-12-27): the LLM picked one revenue and the number went out unasked.
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(_guess(metric)))
    assert run.analysis.status == "needs_clarification"
    assert len(run.analysis.suggestions) == 2 and all(words in chip for chip in run.analysis.suggestions)


@pytest.mark.parametrize(("question", "metric"), [
    ("tiền chạy ads tháng 10/2026", "ad_spend"),  # chỉ có 1 loại chi phí → tin LLM như cũ
    ("cần d.thu qg t10/2026", "attributed_revenue"),
    ("cần d.thu t10/2026\nDùng doanh thu đối soát.", "reconciled_revenue"),
    ("net revenue của tháng 10/2026", "reconciled_revenue"),  # net / thuần = đã trừ huỷ, hoàn = đối soát
])
async def test_a_trace_or_an_answer_is_enough(question, metric):
    accepted = {"verdict": "match", "metric": metric, "quote": question.split()[0]}
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(_guess(metric), accepted))
    assert (run.analysis.status, run.analysis.metrics) == ("ready", [metric])
