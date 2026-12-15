"""Planner: UC03 (ROAS báo cáo vs đối soát) — tỉ lệ, kỳ, luật bằng chứng 2 ROAS."""

import asyncio
from datetime import date

import pytest

from src.agents.planner import (
    PlannerTicket,
    _has_roas_gap_evidence,
    _named_roas_metrics,
    analyze_ticket,
)
from tests.test_agents.planner.support import is_channel_ask_back, metric_output, provider


@pytest.mark.parametrize(("suffix", "expected"), [("", None), (", với ngưỡng 60%", 0.6)])
async def test_uc03_ratio_comes_from_ticket(ticket, ready, suffix, expected):
    ticket = ticket.model_copy(update={"question": ticket.question + suffix})
    ready["filters"]["low_ratio"] = 0.5

    run = await analyze_ticket(ticket, llm=provider(ready))

    assert run.analysis.status == "ready"
    assert run.analysis.filters.low_ratio == expected


async def test_invalid_uc03_ratio_keeps_resolved_period(ticket, ready):
    ticket = ticket.model_copy(update={"question": ticket.question + " Dùng ngưỡng 120%."})

    run = await analyze_ticket(ticket, llm=provider(ready))

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.filters.period_start.isoformat() == "2026-10-01"
    assert run.analysis.filters.low_ratio is None


async def test_clarification_keeps_suggestions():
    # Hai chỉ số trong câu: không phải ca thiếu đúng một slot (#133) → giữ nguyên lời LLM.
    ticket = PlannerTicket(question="Chi phí quảng cáo và ROAS báo cáo dạo này thế nào?")
    output = {"status": "needs_clarification", "suggestions": ["Bạn muốn xem kỳ nào?"]}
    run = await analyze_ticket(ticket, llm=provider(output))
    assert run.analysis.suggestions == output["suggestions"]


# ----- Luật bằng chứng UC03: LLM chọn UC03 cho câu chỉ hỏi MỘT ROAS → chuyển query_metric / hỏi lại -----

ROAS_GAP_CHOICES = [
    "Một con số ROAS báo cáo tổng cho đúng kỳ đã hỏi",
    "Campaign nào có ROAS báo cáo cao nhưng ROAS đối soát thấp",
]


def _uc03_output(period_start, period_end, **filters):
    """Build a ready UC03 LLM answer for one month.

    Args:
        period_start: First day of the month, ISO format.
        period_end: First day of the next month, ISO format.
        **filters: Extra filter fields, e.g. ``exclude_channels``.

    Returns:
        The LLM JSON payload as a dict.
    """
    return {
        "status": "ready", "intent": "UC03", "domains": ["marketing", "sales"],
        "metrics": ["reported_roas", "reconciled_roas"],
        "filters": {"period_start": period_start, "period_end": period_end, **filters},
    }


@pytest.mark.parametrize(
    ("question", "period", "filters", "metric"),
    [
        pytest.param("T9/26 ko tinh gg thi roas bc con dc may?", ("2026-09-01", "2026-10-01"),
                     {"exclude_channels": ["google"]}, "reported_roas", id="K16"),
        # J32 "tru gg ra" → proposal, xem test_uc03_one_roas_with_ascii_tru_asks_back_with_proposal.
        pytest.param("ROAS đối soát tháng 10/2026 là bao nhiêu?", ("2026-10-01", "2026-11-01"), {},
                     "reconciled_roas", id="only_reconciled"),
        # Đối lập "cao nhưng … thấp" nhưng chỉ nêu MỘT loại ROAS → không phải ROAS gap
        pytest.param("Chi phí cao nhưng ROAS báo cáo thấp tháng 10/2026 là bao nhiêu?", ("2026-10-01", "2026-11-01"),
                     {}, "reported_roas", id="contrast_one_roas"),
    ],
)
async def test_uc03_naming_one_roas_becomes_query_metric(monkeypatch, question, period, filters, metric):
    # Kiểm tra LLM chọn UC03 cho câu nêu đúng một nhãn ROAS → ready query_metric metric đó, giữ kỳ + kênh loại của LLM.
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    client = provider(
        _uc03_output(*period, **filters),
        {"verdict": "match", "metric": metric, "quote": "ROAS"},
    )

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert (run.analysis.intent, run.analysis.metrics) == ("query_metric", [metric])
    assert set(run.analysis.domains) == {"marketing"} if metric == "reported_roas" else {"marketing", "sales"}
    assert (run.analysis.filters.period_start.isoformat(), run.analysis.filters.period_end.isoformat()) == period
    assert run.analysis.filters.exclude_channels == filters.get("exclude_channels")
    assert run.analysis.filters.low_ratio is None
    assert client.ainvoke.await_count == 2  # classifier + verifier (đi tiếp guard như ready thường)


ISSUE_130_I1 = (
    "Chiến dịch nào có ROAS báo cáo cao nhưng ROAS thực tế sau đối soát thấp trong tháng 10/2026, ngoại trừ Facebook?"
)


@pytest.mark.parametrize(
    "label",
    ["ROAS thực tế sau đối soát", "ROAS thực tế", "roas thực tế sau đối soát"],
)
def test_roas_thuc_te_names_reconciled_roas(label):
    # Kiểm tra "ROAS thực tế (sau đối soát)" là nhãn ROAS đối soát → câu đối lập nêu đủ 2 loại ROAS là bằng chứng UC03.
    question = f"ROAS báo cáo cao nhưng {label} thấp tháng 10/2026"

    assert _named_roas_metrics(question) == ["reported_roas", "reconciled_roas"]
    assert _has_roas_gap_evidence(question)


async def test_issue_130_i1_keeps_uc03_with_excluded_facebook(monkeypatch):
    # Kiểm tra #130 I1: LLM trả UC03 + loại Facebook → giữ UC03 ready, không hạ xuống query_metric rồi hỏi lại ROAS nào.
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    client = provider(_uc03_output("2026-10-01", "2026-11-01", exclude_channels=["Facebook"]))

    run = await analyze_ticket(PlannerTicket(question=ISSUE_130_I1), llm=client)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.intent == "UC03"
    assert run.analysis.metrics == ["reported_roas", "reconciled_roas"]
    assert run.analysis.filters.exclude_channels == ["facebook"]
    assert run.analysis.filters.channels is None
    assert (run.analysis.filters.period_start, run.analysis.filters.period_end) == (date(2026, 10, 1), date(2026, 11, 1))
    assert client.ainvoke.await_count == 1  # UC03 không qua verifier query_metric


async def test_uc03_one_roas_with_ascii_tru_asks_back_with_proposal(monkeypatch):
    # Kiểm tra J32: UC03 một ROAS → query_metric, nhưng "tru gg ra" không dấu → hỏi lại kênh kèm proposal, không ready.
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    client = provider(
        _uc03_output("2026-11-01", "2026-12-01", exclude_channels=["google"]),
        {"verdict": "match", "metric": "reported_roas", "quote": "ROAS"},
    )

    run = await analyze_ticket(PlannerTicket(question="roas bc t11/26 tru gg ra thi dc bn"), llm=client)

    assert run.analysis.status == "needs_clarification"
    assert is_channel_ask_back(run.analysis.suggestions)
    proposed = run.analysis.proposed
    assert (proposed.status, proposed.intent, proposed.metrics) == ("ready", "query_metric", ["reported_roas"])
    assert proposed.filters.exclude_channels == ["google"]


def test_uc03_to_query_metric_is_logged(monkeypatch, caplog):
    # Kiểm tra mỗi lần chuyển UC03 → query_metric ghi log planner_roas_gap_to_query_metric kèm metric.
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    client = provider(
        _uc03_output("2026-09-01", "2026-10-01", exclude_channels=["google"]),
        {"verdict": "match", "metric": "reported_roas", "quote": "ROAS báo cáo"},
    )

    with caplog.at_level("INFO", logger="ai20k.planner"):
        asyncio.run(analyze_ticket(PlannerTicket(question="T9/26 ko tinh gg thi roas bc con dc may?"), llm=client))

    assert "planner_roas_gap_to_query_metric metric=reported_roas" in caplog.text


@pytest.mark.parametrize(
    "question",
    [
        pytest.param("ROAS tháng 9/2026 bao nhiêu", id="plain_roas"),
        pytest.param("Campaign nào ROAS thấp tháng 9/2026?", id="plain_roas_low"),
    ],
)
async def test_uc03_with_plain_roas_asks_back_with_chips(monkeypatch, question):
    # Kiểm tra câu nói "ROAS" trơn (không nhãn báo cáo / đối soát) + LLM chọn UC03 → hỏi lại với đúng 2 chip.
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    client = provider(_uc03_output("2026-09-01", "2026-10-01"))

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions == ROAS_GAP_CHOICES
    assert run.analysis.intent is None
    assert client.ainvoke.await_count == 1  # không gọi verifier


@pytest.mark.parametrize(
    ("question", "period"),
    [
        pytest.param("Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?",
                     ("2026-10-01", "2026-11-01"), id="reported_vs_reconciled_en"),
        pytest.param("phân tích ROAS gap tháng 9/2026", ("2026-09-01", "2026-10-01"), id="roas_gap_label"),
        pytest.param("ROAS báo cáo và ROAS đối soát tháng 9/2026 của các campaign", ("2026-09-01", "2026-10-01"),
                     id="both_vi_labels"),
        pytest.param("Campaign nào chênh lệch ROAS nhiều nhất tháng 9/2026?", ("2026-09-01", "2026-10-01"),
                     id="chenh_lech"),
        pytest.param("Đợt tháng 5/2026, campaign nào trên trang quảng cáo trông lãi nhưng tính bằng tiền đơn thật thì lỗ?",
                     ("2026-05-01", "2026-06-01"), id="contrast_lai_lo"),
    ],
)
async def test_uc03_with_gap_evidence_stays_ready(monkeypatch, question, period):
    # Kiểm tra câu UC03 chuẩn / nói vòng có bằng chứng gap vẫn ready UC03, không bị hỏi lại.
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)

    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(_uc03_output(*period)))

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.intent == "UC03"
    assert (run.analysis.filters.period_start.isoformat(), run.analysis.filters.period_end.isoformat()) == period


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        pytest.param("ROAS báo cáo tháng 9/2026 không tính Google thi con dc may?", False, id="one_roas"),
        pytest.param("reported_roas và reconciled_roas", True, id="both_snake_case"),
        pytest.param("ROAS nền tảng vs ROAS sau đối soát", True, id="both_alt_labels"),
        pytest.param("Campaign nào ROAS lệch?", True, id="lech"),
        pytest.param("ROAS nhìn đẹp trên nền tảng nhưng hụt sau khi đối chiếu", True, id="dep_nhung_hut"),
        pytest.param("ROAS cao. Nhưng chi phí thấp", False, id="contrast_across_sentences"),
        pytest.param("Campaign nào ROAS thấp?", False, id="only_low"),
        pytest.param("Chi phí cao nhưng ROAS báo cáo thấp", False, id="contrast_with_one_label"),
        pytest.param("ROAS báo cáo tháng 9 ổn nhưng tháng 10 kém", False, id="contrast_one_label_two_months"),
        pytest.param("Reported ROAS ổn nhưng reconciled ROAS kém", True, id="contrast_with_both_labels"),
        # AR02_27: "theo attribution" là phía ROAS báo cáo → đủ 2 phía, không phải "chỉ một ROAS"
        pytest.param("nhìn hiệu quả theo attribution nhưng yếu theo ROAS đối soát", True, id="attribution_vs_reconciled"),
    ],
)
def test_has_roas_gap_evidence(question, expected):
    # Kiểm tra từng loại bằng chứng UC03 (2 nhãn ROAS, "lệch", đối lập tốt/xấu) và các câu không đủ bằng chứng.
    from src.agents.planner import _has_roas_gap_evidence

    assert _has_roas_gap_evidence(question) is expected


K16_QUESTION = "T9/26 ko tinh gg thi roas bc con dc may?"


async def test_roas_gap_chip_1_leads_to_single_reported_roas(monkeypatch):
    # Kiểm tra bấm chip 1 (câu gốc + chip, như ticket_service ghép): LLM trả query_metric reported_roas → ready, 1 kỳ.
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    question = "\n".join([K16_QUESTION, ROAS_GAP_CHOICES[0]])
    client = provider(
        metric_output("query_metric", "reported_roas", ["marketing"], exclude_channels=["google"]),
        {"verdict": "match", "metric": "reported_roas", "quote": "ROAS báo cáo"},
    )

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert (run.analysis.intent, run.analysis.metrics) == ("query_metric", ["reported_roas"])
    assert run.analysis.filters.exclude_channels == ["google"]
    assert run.analysis.filters.compare_start is None  # một kỳ, không có kỳ đối chiếu


@pytest.mark.parametrize(
    ("question", "filters"),
    [
        # Spy LLM thật: K16 + chip 1 mà LLM vẫn chọn UC03 → trước đây hiện lại 2 chip, lặp tới 409
        pytest.param(K16_QUESTION, {"exclude_channels": ["google"]}, id="K16_plus_chip_1"),
        # Câu "ROAS" trơn đã hỏi lại 2 chip; bấm chip 1 thêm nhãn "ROAS báo cáo" → UC03 chuyển đúng sang query_metric
        pytest.param("ROAS tháng 9/2026 bao nhiêu", {}, id="plain_roas_plus_chip_1"),
    ],
)
async def test_roas_gap_chip_1_with_llm_still_uc03_becomes_query_metric(monkeypatch, question, filters):
    # Kiểm tra bấm chip 1 mà LLM vẫn trả UC03 → chuyển query_metric reported_roas, không hiện lại chip (hết vòng lặp).
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    client = provider(
        _uc03_output("2026-09-01", "2026-10-01", **filters),
        {"verdict": "match", "metric": "reported_roas", "quote": "ROAS báo cáo"},
    )

    run = await analyze_ticket(PlannerTicket(question="\n".join([question, ROAS_GAP_CHOICES[0]])), llm=client)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert (run.analysis.intent, run.analysis.metrics) == ("query_metric", ["reported_roas"])
    assert run.analysis.filters.exclude_channels == filters.get("exclude_channels")
    assert (run.analysis.filters.period_start.isoformat(), run.analysis.filters.period_end.isoformat()) == (
        "2026-09-01", "2026-10-01",
    )


async def test_roas_gap_chip_2_is_gap_evidence_and_stays_uc03(monkeypatch):
    # Kiểm tra bấm chip 2: câu ghép nêu đủ 2 loại ROAS → LLM trả UC03 thì giữ ready UC03, không hỏi lại vòng nữa.
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    question = "\n".join([K16_QUESTION, ROAS_GAP_CHOICES[1]])

    run = await analyze_ticket(
        PlannerTicket(question=question), llm=provider(_uc03_output("2026-09-01", "2026-10-01", exclude_channels=["google"]))
    )

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.intent == "UC03"


@pytest.mark.parametrize("word", ["so sánh", "đối chiếu", "kỳ trước", "kỳ khác", "chỉ"])
def test_roas_gap_choices_avoid_words_that_derail_the_click(word):
    # Kiểm tra chip không chứa từ làm hỏng lượt bấm: "so sánh" → compare_period (502), nhắc kỳ khác → LLM hỏi
    # kỳ đối chiếu, "chỉ" / "đối chiếu" → guard kênh đọc thành mệnh đề kênh / so sánh kênh.
    assert all(word not in choice.casefold() for choice in ROAS_GAP_CHOICES)
