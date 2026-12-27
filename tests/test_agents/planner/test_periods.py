"""Planner: đọc kỳ (tháng, quý, khoảng ngày, năm 2 chữ số, NFD, so sánh 2 kỳ)."""

from datetime import date
from unittest.mock import AsyncMock, Mock

import pytest

from src.agents.plan_builder import build_query_plan
from src.agents.planner import (
    _NON_CONTIGUOUS_SUM_SUGGESTION,
    PlannerError,
    PlannerTicket,
    _expand_short_years,
    analyze_ticket,
    explicit_low_ratio,
    range_intent,
    resolve_periods,
    ticket_periods,
)
from src.agents.query_registry import canonical_channel
from src.services.executor import DevQueryValidator
from tests.test_agents.planner.support import PARTIAL_MONTH_ASK_BACK, metric_output, provider


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Compare Reported ROAS for target January 2026 and base March 2026.", "2026-03-01"),
        ("Compare Reported ROAS for January 2026 and March.", None),
    ],
)
async def test_english_named_month_comparison_requires_two_grounded_periods(question, expected, ready):
    ready.update(intent="compare_period", domains=["marketing"], metrics=["reported_roas"])
    ready["filters"].update(compare_start="2026-03-01", compare_end="2026-04-01")
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(ready))
    assert run.analysis.status == ("ready" if expected else "needs_clarification")
    filters = run.analysis.model_dump(mode="json")["filters"]
    assert filters["period_start"] == "2026-01-01"
    assert filters["compare_start"] == expected


@pytest.mark.parametrize(
    ("phrase", "included", "excluded", "status", "expected"),
    [
        ("tất cả các kênh", None, None, "ready", None),
        ("chỉ Facebook", ["Facebook"], None, "ready", None),
        ("ngoại trừ Facebook", None, ["Facebook"], "ready", ["facebook"]),
        ("không tính Facebook", None, ["Facebook"], "ready", ["facebook"]),
        ("bỏ Facebook", None, ["Facebook"], "ready", ["facebook"]),
        ("tất cả các kênh trừ Facebook", None, ["Facebook"], "ready", ["facebook"]),
        ("excluding Facebook", None, ["Facebook"], "ready", ["facebook"]),
        ("loại trừ Facebook và TikTok", None, ["Facebook", "TikTok"], "ready", ["facebook", "tiktok"]),
        ("loại trừ Facebook", None, ["Facebook", "facebook"], "ready", ["facebook"]),
        ("chỉ Facebook và TikTok, trừ Google", ["Facebook", "TikTok"], ["Google"], "ready", ["google"]),
        ("chỉ Facebook nhưng trừ Facebook", ["Facebook"], ["facebook"], "needs_clarification", None),
        ("loại trừ MySpace", None, ["MySpace"], "unsupported", None),
        ("bỏ Facebook", ["Facebook"], None, "needs_clarification", None),
        ("loại trừ Facebook và TikTok", None, ["Facebook"], "needs_clarification", None),
        ("chỉ Facebook", None, ["Facebook"], "needs_clarification", None),
        ("loại trừ Facebook", ["Facebook"], None, "needs_clarification", None),
        ("chỉ Facebook nhưng loại trừ Facebook", None, ["Facebook"], "needs_clarification", None),
        ("loại trừ MySpace", None, None, "needs_clarification", None),
        # A comma-listed name without "kênh" is plain text; "kênh MySpace" stays an unknown channel.
        ("loại trừ Facebook, MySpace", None, ["Facebook"], "ready", ["facebook"]),
        ("loại trừ Facebook, kênh MySpace", None, ["Facebook"], "needs_clarification", None),
        ("loại trừ Facebook và MySpace", None, ["Facebook"], "needs_clarification", None),
    ],
)
async def test_channel_scope(ticket, ready, phrase, included, excluded, status, expected):
    ticket.question += f" Phạm vi kênh: {phrase}."
    ready["filters"].update(channels=included, exclude_channels=excluded)
    run = await analyze_ticket(ticket, llm=provider(ready))
    assert run.analysis.status == status
    if status == "ready":
        assert run.analysis.filters.exclude_channels == expected
        assert run.analysis.filters.channels == ([c.lower() for c in included] if included else None)


@pytest.mark.parametrize("case", ["missing", "missing_year", "missing_comparison"])
async def test_ready_with_missing_required_period_becomes_clarification(ticket, ready, case):
    if case == "missing":
        ticket = PlannerTicket(question="Campaign nào có chênh lệch ROAS?")
        ready["filters"] = None
    elif case == "missing_year":
        ticket = PlannerTicket(question="Tháng 10, campaign nào có chênh lệch ROAS?")
    else:
        ready["intent"] = "compare_period"
        ready["metrics"] = ["reconciled_roas"]
    client = provider(ready)
    run = await analyze_ticket(ticket, llm=client)
    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions
    assert run.attempts == client.ainvoke.await_count == 1
    if case == "missing_comparison":
        assert run.analysis.filters.period_start.isoformat() == "2026-10-01"
        assert run.analysis.filters.period_end.isoformat() == "2026-11-01"
        assert run.analysis.suggestions == ["Cung cấp kỳ đối chiếu, kèm năm."]


async def test_explicit_period_hint_can_supply_year(ready):
    ticket = PlannerTicket(question="Campaign nào có chênh lệch ROAS?", period_hint="2026-10")
    ready["filters"]["period_end"] = "2026-10-31"
    run = await analyze_ticket(ticket, llm=provider(ready))
    assert run.analysis.status == "ready"
    assert run.analysis.filters.period_end.isoformat() == "2026-11-01"


async def test_named_month_normalizes_exclusive_end(ticket, ready):
    ready["filters"]["period_end"] = "2026-10-31"
    run = await analyze_ticket(ticket, llm=provider(ready))
    assert run.analysis.filters.period_end.isoformat() == "2026-11-01"


async def test_iso_week_can_start_in_previous_calendar_year(ready):
    ticket = PlannerTicket(question="Campaign nào có chênh lệch ROAS?", grain="week", period_hint="2026-W01")
    ready["filters"] = {"period_start": "2025-12-29", "period_end": "2026-01-04"}
    run = await analyze_ticket(ticket, llm=provider(ready))
    assert run.analysis.status == "ready"
    assert run.analysis.filters.grain == "week"
    assert run.analysis.filters.period_end.isoformat() == "2026-01-05"


async def test_invented_comparison_is_not_ready(ready):
    ticket = PlannerTicket(question="So sánh ad_spend tháng 10/2026")
    ready.update(intent="compare_period", metrics=["ad_spend"], domains=["marketing"])
    ready["filters"].update(compare_start="2026-08-01", compare_end="2026-09-01")

    run = await analyze_ticket(ticket, llm=provider(ready))

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.filters.period_start.isoformat() == "2026-10-01"
    assert run.analysis.filters.compare_start is None


async def test_hint_cannot_turn_only_named_target_into_comparison_base(ready):
    ticket = PlannerTicket(question="So sánh ad_spend tháng 10/2026", period_hint="2026-11")
    ready.update(intent="compare_period", metrics=["ad_spend"], domains=["marketing"])
    ready["filters"] = {
        "period_start": "2026-11-01",
        "period_end": "2026-12-01",
        "compare_start": "2026-10-01",
        "compare_end": "2026-11-01",
    }

    run = await analyze_ticket(ticket, llm=provider(ready))

    assert run.analysis.status == "needs_clarification"


async def test_two_explicit_comparison_periods_preserve_roles(ready):
    ticket = PlannerTicket(question="So sánh ad_spend tháng 10/2026 với quý 3/2026")
    ready.update(intent="compare_period", metrics=["ad_spend"], domains=["marketing"])
    ready["filters"] = {
        "period_start": "2026-07-01",
        "period_end": "2026-09-30",
        "compare_start": "2026-10-01",
        "compare_end": "2026-11-01",
    }

    run = await analyze_ticket(ticket, llm=provider(ready))

    assert run.analysis.status == "ready"
    assert run.analysis.filters.period_start.isoformat() == "2026-10-01"
    assert run.analysis.filters.compare_start.isoformat() == "2026-07-01"
    assert run.analysis.filters.compare_end.isoformat() == "2026-10-01"


@pytest.mark.parametrize(
    ("question", "target", "base"),
    [
        ("So sánh tháng 9/2026 với tháng 10/2026", ("2026-10-01", "2026-11-01"), ("2026-09-01", "2026-10-01")),
        ("So sánh tháng 10/2026 với tháng 9/2026", ("2026-10-01", "2026-11-01"), ("2026-09-01", "2026-10-01")),
        (
            "Lấy tháng 10/2026 làm kỳ gốc, so sánh với tháng 9/2026",
            ("2026-09-01", "2026-10-01"),
            ("2026-10-01", "2026-11-01"),
        ),
        (
            "So sánh kỳ chính: tháng 9/2026 với kỳ gốc: tháng 10/2026",
            ("2026-09-01", "2026-10-01"),
            ("2026-10-01", "2026-11-01"),
        ),
    ],
)
async def test_comparison_roles_follow_explicit_labels_or_chronology(ready, question, target, base):
    ready.update(intent="compare_period", metrics=["reconciled_roas"], filters={})

    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(ready))

    assert run.analysis.status == "ready"
    filters = run.analysis.filters.model_dump(mode="json")
    assert (filters["period_start"], filters["period_end"]) == target
    assert (filters["compare_start"], filters["compare_end"]) == base


@pytest.mark.parametrize(
    "question",
    [
        "So sánh tháng 10/2026",
        "So sánh tháng 9 với tháng 10",
        "So sánh kỳ trước với kỳ này",
        "So sánh tháng 9/2026 làm kỳ gốc với tháng 10/2026 làm kỳ gốc",
    ],
)
async def test_comparison_with_missing_or_conflicting_periods_clarifies(ready, question):
    ready.update(
        intent="compare_period",
        metrics=["reconciled_roas"],
        filters={"period_start": "2026-10-01", "compare_start": "2026-09-01"},
    )

    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(ready))

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions
    assert run.analysis.filters.compare_start is None


@pytest.mark.parametrize(("hint", "status"), [("2026-10", "ready"), ("2026-11", "needs_clarification")])
async def test_partial_month_requires_compatible_hint(ready, hint, status):
    ticket = PlannerTicket(question="UC03 tháng 10", period_hint=hint)

    run = await analyze_ticket(ticket, llm=provider(ready))

    assert run.analysis.status == status


@pytest.mark.parametrize("month", ["", "tháng 10/2026 "])
async def test_explicit_date_range_includes_last_day(ready, month):
    """Kiểm tra khoảng ngày tính cả ngày cuối (end = 21/10), và vì nằm gọn trong tháng 10 nên hỏi lại.

    Trước đây ready, nhưng báo cáo gắn nhãn kỳ "2026-10" (khóa join period) như cả tháng.
    """
    ticket = PlannerTicket(question=f"UC03 {month}từ 10/10/2026 đến 20/10/2026")
    ready["filters"].update(period_start="2026-10-10", period_end="2026-10-20")

    run = await analyze_ticket(ticket, llm=provider(ready))

    assert run.analysis.status == "needs_clarification"
    assert PARTIAL_MONTH_ASK_BACK in run.analysis.suggestions
    assert run.analysis.filters.period_start.isoformat() == "2026-10-10"
    assert run.analysis.filters.period_end.isoformat() == "2026-10-21"


async def test_relative_period_with_unrelated_year_requires_clarification(ready):
    ticket = PlannerTicket(question="UC03 tháng gần nhất cho campaign mã 2026")

    run = await analyze_ticket(ticket, llm=provider(ready))

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.filters.period_start is None


async def test_out_of_range_quarter_requires_clarification(ready):
    ticket = PlannerTicket(question="UC03 quý 4/9999")

    run = await analyze_ticket(ticket, llm=provider(ready))

    assert run.analysis.status == "needs_clarification"
    assert run.attempts == 1


async def test_provider_error_is_sanitized_and_not_retried(ticket):
    client = Mock(ainvoke=AsyncMock(side_effect=RuntimeError("private provider message")))
    with pytest.raises(PlannerError, match="^provider_request_failed$") as exc:
        await analyze_ticket(ticket, llm=client)
    assert exc.value.attempts == client.ainvoke.await_count == 1
    assert exc.value.__suppress_context__


async def test_uc03_two_months_not_truncated(ready):
    ticket = PlannerTicket(question="UC03 tháng 9/2026 đến tháng 10/2026")

    ready["filters"] = {
        "period_start": "2026-09-01",
        "period_end": "2026-11-01",
    }

    run = await analyze_ticket(ticket, llm=provider(ready))

    assert run.analysis.status == "ready"
    assert run.analysis.filters.period_start.isoformat() == "2026-09-01"
    assert run.analysis.filters.period_end.isoformat() == "2026-11-01"


async def test_quarter_conflicting_hint_returns_clarification(ready):
    ticket = PlannerTicket(
        question="ROAS gap quý 3/2026",
        period_hint="2026-10",
    )

    ready["filters"] = {
        "period_start": "2026-07-01",
        "period_end": "2026-10-01",
    }

    run = await analyze_ticket(ticket, llm=provider(ready))

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions
    assert run.attempts == 1


# ----- Từ vựng miền dùng chung: kỳ, nhãn vai trò, low_ratio, alias kênh -----


@pytest.mark.parametrize(
    ("text", "window"),
    [
        ("quý 3 năm 2026", (date(2026, 7, 1), date(2026, 10, 1))),
        ("quý 3/2026", (date(2026, 7, 1), date(2026, 10, 1))),
        ("Q4/2026", (date(2026, 10, 1), date(2027, 1, 1))),
        ("năm 2026", (date(2026, 1, 1), date(2027, 1, 1))),
        ("cả năm 2025", (date(2025, 1, 1), date(2026, 1, 1))),
    ],
)
def test_ticket_periods_reads_quarter_and_year(text, window):
    windows, partial, _, _ = ticket_periods(PlannerTicket(question=f"Xem chi phí {text}"), False)
    assert (windows, partial) == ([window], [])


@pytest.mark.parametrize("label", ["mốc đối chiếu", "kỳ tham chiếu", "baseline", "kỳ gốc"])
def test_comparison_base_role_labels(label):
    question = f"So sánh kỳ chính 2026-10 với {label} 2026-08"
    _, _, _, roles = ticket_periods(PlannerTicket(question=question), True)
    assert roles == {"target": (date(2026, 10, 1), date(2026, 11, 1)), "base": (date(2026, 8, 1), date(2026, 9, 1))}


@pytest.mark.parametrize(
    "text", ["low ratio 70%", "low_ratio 0.7", "tiêu chí thấp 70%", "tỷ lệ thấp 70%", "ngưỡng 70%"],
)
def test_explicit_low_ratio_labels(text):
    assert explicit_low_ratio(f"Đổi {text}") == 0.7


@pytest.mark.parametrize(
    ("name", "canonical"),
    [("gg", "google"), ("GG Ads", "google"), ("Google Ads", "google"), ("fb", "facebook"),
     ("Meta", "facebook"), ("tt", "tt"), ("TikTok", "tiktok"), ("Zalo", "zalo"),
     ("FB Ads", "facebook"), ("Facebook Ads", "facebook"), ("TikTok Ads", "tiktok"),
     ("mail", "email"), ("E-mail", "email")],
)
def test_canonical_channel_aliases(name, canonical):
    assert canonical_channel(name) == canonical


@pytest.mark.parametrize(
    ("text", "window", "partial"),
    [
        ("nửa đầu năm 2026", (date(2026, 1, 1), date(2026, 7, 1)), []),
        ("6 tháng cuối năm 2026", (date(2026, 7, 1), date(2027, 1, 1)), []),
        ("đầu năm 2026", None, [("năm", 2026)]),
        ("cuối năm 2026", None, [("năm", 2026)]),
        ("giữa năm 2026", None, [("năm", 2026)]),
        ("3 tháng đầu năm 2026", None, [("năm", 2026)]),
    ],
)
def test_ticket_periods_modified_year(text, window, partial):
    windows, found_partial, _, _ = ticket_periods(PlannerTicket(question=f"Chi phí {text}"), False)
    assert (windows, found_partial) == ([window] if window else [], partial)


@pytest.mark.parametrize(
    ("question", "window"),
    [
        ("Chi phí quảng cáo nửa đầu năm 2026", (date(2026, 1, 1), date(2026, 7, 1))),
        ("Chi phí quảng cáo đầu năm 2026", None),  # như trước bước 9: thiếu kỳ → hỏi kỳ
    ],
)
async def test_analyze_ticket_modified_year_is_not_whole_year(question, window):
    client = provider(
        {"status": "ready", "intent": "query_metric", "metrics": ["ad_spend"], "domains": ["marketing"]},
        {"verdict": "match", "metric": "ad_spend", "quote": "Chi phí quảng cáo"},
    )
    run = await analyze_ticket(PlannerTicket(question=question), llm=client)
    filters = run.analysis.filters
    assert (filters.period_start, filters.period_end) != (date(2026, 1, 1), date(2027, 1, 1))
    if window is None:
        assert run.analysis.status == "needs_clarification"
        assert filters.period_start is None
        assert "Cung cấp kỳ chính, kèm năm." in run.analysis.suggestions
    else:
        assert (filters.period_start, filters.period_end) == window


# ----- Năm 2 chữ số sau chữ "năm" (held-out 7 K06) -----


@pytest.mark.parametrize(
    ("text", "windows", "partial"),
    [
        ("Tháng 11 năm 26", [(date(2026, 11, 1), date(2026, 12, 1))], []),  # K06
        ("tháng 3 năm 25", [(date(2025, 3, 1), date(2025, 4, 1))], []),
        ("quý 2 năm 26", [(date(2026, 4, 1), date(2026, 7, 1))], []),
        ("tháng 1 năm 20", [(date(2020, 1, 1), date(2020, 2, 1))], []),  # biên dưới
        ("tháng 12 năm 39", [(date(2039, 12, 1), date(2040, 1, 1))], []),  # biên trên
        ("tháng 3 năm 99", [], [("tháng", 3)]),  # ngoài 20–39: không đoán 1999 / 2099 → thiếu năm
        ("tháng 3 năm 19", [], [("tháng", 3)]),
        ("tháng 3 năm 40", [], [("tháng", 3)]),
        ("tháng 3 năm 2026", [(date(2026, 3, 1), date(2026, 4, 1))], []),  # 4 chữ số như cũ
    ],
)
def test_ticket_periods_two_digit_year_after_nam(text, windows, partial):
    found, found_partial, _, _ = ticket_periods(PlannerTicket(question=f"Chi phí quảng cáo {text}"), False)
    assert (found, found_partial) == (windows, partial)


async def test_k06_two_digit_year_is_ready():
    # Trước: "năm 26" không được đọc → "Cung cấp kỳ chính, kèm năm." dù câu rõ nghĩa.
    question = "Tháng 11 năm 26 chốt spend cả nhà hết nhiêu z?"
    client = provider(
        {"status": "ready", "intent": "query_metric", "metrics": ["ad_spend"], "domains": ["marketing"]},
        {"verdict": "match", "metric": "ad_spend", "quote": "spend"},
    )
    ticket = PlannerTicket(question=question)
    run = await analyze_ticket(ticket, llm=client)
    assert run.analysis.status == "ready", run.analysis.suggestions
    assert (run.analysis.filters.period_start, run.analysis.filters.period_end) == (date(2026, 11, 1), date(2026, 12, 1))
    # Spy: cả Planner lẫn verifier nhận "năm 2026"; ticket gốc giữ "năm 26" để hiển thị.
    planner_call, verifier_call = client.ainvoke.await_args_list
    for call in (planner_call, verifier_call):
        human = call.args[0][-1].content
        assert "năm 2026" in human and "năm 26 " not in human
    assert ticket.question == question


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Tháng 11 năm 26 chốt spend", "Tháng 11 năm 2026 chốt spend"),
        ("quý 2 NĂM 20", "quý 2 NĂM 2020"),  # biên dưới, không phân biệt hoa/thường
        ("tháng 12 năm 39?", "tháng 12 năm 2039?"),  # biên trên
        ("tháng 3 năm 19", "tháng 3 năm 19"),  # ngoài 20–39: giữ để hỏi lại
        ("tháng 3 năm 40", "tháng 3 năm 40"),
        ("tháng 3 năm 2026", "tháng 3 năm 2026"),  # đã đủ 4 chữ số
        ("mùa 26/27", "mùa 26/27"),  # không có chữ "năm" phía trước
        ("năm 26/27", "năm 26/27"),  # "NN/" là dải khác, không phải năm ngắn
        ("tháng 26 ngày", "tháng 26 ngày"),
    ],
)
def test_expand_short_years_only_after_nam(text, expected):
    assert _expand_short_years(text) == expected


@pytest.mark.parametrize("question", ["Chi phí quảng cáo tháng 3 năm 99", "Chi phí quảng cáo tháng 3 năm 99 là bao nhiêu?"])
async def test_out_of_range_two_digit_year_asks_back(question):
    client = provider(
        {"status": "ready", "intent": "query_metric", "metrics": ["ad_spend"], "domains": ["marketing"]},
        {"status": "ready", "metric": "ad_spend", "quote": "Chi phí quảng cáo"},
    )
    run = await analyze_ticket(PlannerTicket(question=question), llm=client)
    assert run.analysis.status == "needs_clarification"
    assert run.analysis.proposed is None  # nhiều năm có tháng 3 → không đoán năm
    assert run.analysis.suggestions and all(chip.startswith("Tháng 3/") for chip in run.analysis.suggestions)
    assert "năm 99" in client.ainvoke.await_args_list[0].args[0][-1].content  # ngoài khoảng: LLM thấy nguyên văn


# ----- Unicode NFD (gõ dấu tổ hợp): Planner phải đọc kỳ như câu NFC -----


def test_planner_ticket_normalizes_question_to_nfc():
    """Kiểm tra PlannerTicket đưa câu NFD về NFC (regex đọc kỳ chạy trên câu này)."""
    from unicodedata import normalize

    nfd = normalize("NFD", "Tổng chi phí quảng cáo tháng 10/2026")
    assert nfd != normalize("NFC", nfd)

    assert PlannerTicket(question=nfd).question == normalize("NFC", nfd)


async def test_nfd_question_resolves_same_period_as_nfc(ready):
    """Kiểm tra câu NFD ra ready đúng tháng 10/2026 như câu NFC (trước đây hỏi lại vì regex không khớp)."""
    from unicodedata import normalize

    question = normalize("NFD", "Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?")

    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(ready))

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert (run.analysis.filters.period_start, run.analysis.filters.period_end) == (date(2026, 10, 1), date(2026, 11, 1))


# ----- Quý + cộng dồn nhiều tháng (held-out 7 K20, held-out 6 J14) -----


@pytest.mark.parametrize(
    ("text", "window"),
    [
        ("Q3/2026", (date(2026, 7, 1), date(2026, 10, 1))),
        ("Q3/26", (date(2026, 7, 1), date(2026, 10, 1))),
        ("Q3 năm 2026", (date(2026, 7, 1), date(2026, 10, 1))),  # K20: trước đọc thành cả năm 2026
        ("Q1 2026", (date(2026, 1, 1), date(2026, 4, 1))),
        ("Q2/2026", (date(2026, 4, 1), date(2026, 7, 1))),
        ("quý 3 năm 2026", (date(2026, 7, 1), date(2026, 10, 1))),
        ("quý 4 năm 2026", (date(2026, 10, 1), date(2027, 1, 1))),
        ("quý III năm 2026", (date(2026, 7, 1), date(2026, 10, 1))),
        ("quý iv/2026", (date(2026, 10, 1), date(2027, 1, 1))),
        ("T8 + T9/2026", (date(2026, 8, 1), date(2026, 10, 1))),  # T8 mượn năm của T9/2026
        ("T9/26", (date(2026, 9, 1), date(2026, 10, 1))),
        ("tháng 8 và tháng 9 năm 2026", (date(2026, 8, 1), date(2026, 10, 1))),  # J14: không so sánh vẫn mượn năm
    ],
)
def test_code_reads_quarters_and_short_months(text, window):
    assert resolve_periods(PlannerTicket(question=f"Chi phí quảng cáo {text}"), False) == (window, None)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Gộp số liệu tháng 8 và tháng 9 năm 2026 lại thì tổng doanh thu đối soát được bao nhiêu?", True),
        ("Q3 năm 2026 bên email mang về tổng cộng được mấy triệu dt quy gán thế?", True),
        ("tổng chi phí quảng cáo T8 + T9/2026", True),
        ("Chi phí quảng cáo tháng 8 so với tháng 9 năm 2026", False),  # so sánh
        ("Tổng chi phí quảng cáo theo từng tháng trong Q3/2026", False),  # theo từng tháng = trend
        ("Biến động tổng chi phí quảng cáo Q3/2026", False),
        ("Tổng chi phí quảng cáo tháng 10/2026", False),  # một tháng
    ],
)
def test_one_sum_over_a_range(question, expected):
    assert (range_intent(PlannerTicket(question=question)) == "query_metric") is expected


@pytest.mark.parametrize(
    ("question", "llm", "metric", "window"),
    [
        pytest.param(
            "Q3 năm 2026 bên email mang về tổng cộng được mấy triệu dt quy gán thế?",
            metric_output("trend_analysis", "attributed_revenue", ["marketing"], channels=["email"],
                           period_start="2026-01-01", period_end="2027-01-01"),  # LLM: trend + cả năm
            "attributed_revenue", (date(2026, 7, 1), date(2026, 10, 1)), id="K20",
        ),
        pytest.param(
            "Gộp số liệu tháng 8 và tháng 9 năm 2026 lại thì tổng doanh thu đối soát được bao nhiêu?",
            metric_output("compare_period", "reconciled_revenue", ["sales"], period_start="2026-09-01",
                           period_end="2026-10-01", compare_start="2026-08-01", compare_end="2026-09-01"),
            "reconciled_revenue", (date(2026, 8, 1), date(2026, 10, 1)), id="J14",
        ),
        pytest.param(
            "Chi phí quảng cáo Q2/2026",
            metric_output("query_metric", "ad_spend", ["marketing"], period_start="2026-04-01",
                           period_end="2026-05-01"),  # LLM lệch: chỉ tháng 4 → code ghi đè cả quý
            "ad_spend", (date(2026, 4, 1), date(2026, 7, 1)), id="Q2",
        ),
        pytest.param(
            "Chi phí quảng cáo quý 4 năm 2026",
            metric_output("query_metric", "ad_spend", ["marketing"]),
            "ad_spend", (date(2026, 10, 1), date(2027, 1, 1)), id="quy4",
        ),
        pytest.param(
            "Tổng chi phí quảng cáo T8 + T9/2026",
            metric_output("compare_period", "ad_spend", ["marketing"]),
            "ad_spend", (date(2026, 8, 1), date(2026, 10, 1)), id="T8+T9",
        ),
    ],
)
async def test_cumulative_range_is_query_metric_over_the_whole_span(question, llm, metric, window):
    quote = {"attributed_revenue": "dt quy gán", "reconciled_revenue": "doanh thu đối soát"}.get(
        metric, "chi phí quảng cáo"
    )
    client = provider(llm, {"verdict": "match", "metric": metric, "quote": quote})

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    analysis = run.analysis
    assert analysis.status == "ready", analysis.suggestions
    assert analysis.intent == "query_metric"
    assert (analysis.filters.period_start, analysis.filters.period_end) == window
    assert analysis.filters.compare_start is None and analysis.trend_periods is None
    plan = build_query_plan(analysis, validator=DevQueryValidator(), max_rows_scanned=100)
    assert plan.status == "ready", plan.error
    assert [operation.op for operation in plan.plan.operations][-1] == "query_metric"


async def test_month_versus_month_stays_compare_period():
    question = "Chi phí quảng cáo tháng 8 so với tháng 9 năm 2026"
    client = provider(metric_output("compare_period", "ad_spend", ["marketing"]))
    run = await analyze_ticket(PlannerTicket(question=question), llm=client)
    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.intent == "compare_period"
    assert (run.analysis.filters.compare_start, run.analysis.filters.period_start) == (date(2026, 8, 1), date(2026, 9, 1))


async def test_per_month_wording_in_a_quarter_stays_trend():
    question = "Biến động chi phí quảng cáo theo từng tháng trong Q3/2026"
    client = provider(metric_output("trend_analysis", "ad_spend", ["marketing"]))
    run = await analyze_ticket(PlannerTicket(question=question), llm=client)
    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.intent == "trend_analysis"
    assert len(run.analysis.trend_periods) == 3


@pytest.mark.parametrize(
    "llm",
    [
        pytest.param(metric_output("query_metric", "ad_spend", ["marketing"]), id="query_metric_no_period"),
        pytest.param(
            metric_output("query_metric", "ad_spend", ["marketing"], period_start="2026-08-01", period_end="2026-11-01"),
            id="query_metric_span_08_10",
        ),
        pytest.param(
            metric_output("compare_period", "ad_spend", ["marketing"], period_start="2026-10-01",
                           period_end="2026-11-01", compare_start="2026-08-01", compare_end="2026-09-01"),
            id="compare_period",
        ),
    ],
)
async def test_summing_non_adjacent_months_asks_back(llm):
    """Kiểm tra "tháng 8 và tháng 10 cộng lại" (tháng rời) không thành query_metric 08–10 mà phải hỏi lại.

    Cộng dồn chỉ hợp lệ trên các tháng liền nhau; lấy cả khoảng 08–10 sẽ cộng lén tháng 9.
    Dù LLM trả query_metric (có / không kèm kỳ) hay compare_period, Planner phải hỏi lại.
    """
    question = "tổng chi phí quảng cáo tháng 8 và tháng 10/2026 cộng lại"
    client = provider(llm, {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"})

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    analysis = run.analysis
    assert analysis.status == "needs_clarification", (analysis.intent, analysis.filters)
    assert analysis.suggestions
    if llm["intent"] == "compare_period":
        # Kỳ so sánh T10 vs T8 đọc được → phải là câu hỏi lại riêng cho tổng trên tháng rời.
        assert analysis.suggestions == [_NON_CONTIGUOUS_SUM_SUGGESTION]


async def test_comparing_non_adjacent_months_stays_compare_period():
    """Đối chứng: "tháng 8 so với tháng 10/2026" (có "so với", không có chữ cộng dồn) vẫn là compare_period ready."""
    question = "Chi phí quảng cáo tháng 8 so với tháng 10/2026"
    client = provider(metric_output("compare_period", "ad_spend", ["marketing"]))

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.intent == "compare_period"
    assert (run.analysis.filters.compare_start, run.analysis.filters.period_start) == (date(2026, 8, 1), date(2026, 10, 1))


# ----- Khoảng tháng "từ tháng A đến (hết) tháng B/YYYY" + "đến hết ngày" (held-out H01 / H17 / J16 / K19) -----


@pytest.mark.parametrize(
    ("question", "window"),
    [
        pytest.param(
            "Tổng chi phí quảng cáo từ tháng 8 đến hết tháng 11 năm 2026 là bao nhiêu?",
            (date(2026, 8, 1), date(2026, 12, 1)), id="H01",
        ),
        pytest.param(
            "Tính tổng doanh thu quy gán từ 01/08/2026 đến hết ngày 31/10/2026 giúp chị.",
            (date(2026, 8, 1), date(2026, 11, 1)), id="H17",
        ),
        pytest.param(
            "Tính ROAS đối soát chung cho cả giai đoạn từ tháng 9 tới hết tháng 11/2026 giúp mình nhé.",
            (date(2026, 9, 1), date(2026, 12, 1)), id="J16",
        ),
        pytest.param(
            "Cộng dồn tiền chạy quảng cáo kể từ tháng 8 cho tới hết tháng 11/2026 thì mình đã chi hết nhiêu rồi?",
            (date(2026, 8, 1), date(2026, 12, 1)), id="K19",
        ),
    ],
)
def test_month_range_and_until_end_of_day_read_as_one_cumulative_span(question, window):
    """Kiểm tra câu tổng trên khoảng tháng / khoảng ngày "đến hết": đọc ra 1 khoảng liền và nhận là cộng dồn.

    Trước đây "từ tháng 8" (thiếu năm, không mượn được năm qua "đến") thành kỳ thiếu → hỏi lại;
    "đến hết ngày" làm vỡ date_range; "chung cho cả giai đoạn" không được coi là chữ cộng dồn.
    """
    ticket = PlannerTicket(question=question)

    assert resolve_periods(ticket, False) == (window, None)
    assert range_intent(ticket) == "query_metric"


async def test_month_range_with_trend_wording_stays_trend_over_four_months():
    """Đối chứng: "xu hướng … từ tháng 8 đến tháng 11/2026" vẫn là trend 4 tháng, không bị gộp thành tổng."""
    question = "xu hướng chi phí quảng cáo từ tháng 8 đến tháng 11/2026"
    client = provider(metric_output("trend_analysis", "ad_spend", ["marketing"]))

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert range_intent(PlannerTicket(question=question)) is None
    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.intent == "trend_analysis"
    assert [start for start, _ in run.analysis.trend_periods] == [date(2026, month, 1) for month in (8, 9, 10, 11)]


async def test_month_range_without_cumulative_word_still_reads_the_span():
    """Khóa hành vi #109: "chi phí từ tháng 8 đến tháng 11/2026" (không có chữ tổng) vẫn đọc ra kỳ 08–11.

    Từ 2026-12-27 code quyết: từng tháng + dòng cộng (Khuê), dù LLM chọn 1 số tổng.
    Trước khi có nhánh khoảng tháng, "tháng 8" thiếu năm nên câu này bị hỏi lại.
    """
    question = "chi phí quảng cáo từ tháng 8 đến tháng 11/2026"
    client = provider(
        metric_output("query_metric", "ad_spend", ["marketing"]),
        {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"},
    )

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert range_intent(PlannerTicket(question=question)) == "trend_analysis"
    analysis = run.analysis
    assert analysis.status == "ready", analysis.suggestions
    assert analysis.intent == "trend_analysis" and len(analysis.trend_periods) == 4
    assert (analysis.filters.period_start, analysis.filters.period_end) == (date(2026, 8, 1), date(2026, 12, 1))
    plan = build_query_plan(analysis, validator=DevQueryValidator(), max_rows_scanned=100)
    assert plan.status == "ready", plan.error
    assert [query.period for query in plan.plan.queries] == ["2026-08", "2026-09", "2026-10", "2026-11"]


@pytest.mark.parametrize(
    ("text", "window"),
    [
        ("từ tháng 8 đến hết tháng 11/26", (date(2026, 8, 1), date(2026, 12, 1))),
        ("kể từ tháng 9 cho tới tháng 11 năm 26", (date(2026, 9, 1), date(2026, 12, 1))),
        ("từ tháng 1 đến tháng 3/2027", (date(2027, 1, 1), date(2027, 4, 1))),  # 4 chữ số vẫn như cũ
        ("từ tháng 10 đến tháng 12 2026", (date(2026, 10, 1), date(2027, 1, 1))),  # tháng 12 → sang năm sau
    ],
)
def test_month_range_reads_two_digit_year_like_t_month(text, window):
    """Kiểm tra khoảng tháng nhận năm 2 chữ số sau "/" hoặc "năm" (qua _full_year, như "T9/26")."""
    assert resolve_periods(PlannerTicket(question=f"Tổng chi phí quảng cáo {text}"), False) == (window, None)


async def test_reversed_month_range_asks_back():
    """Đối chứng: "từ tháng 11 đến tháng 8/2026" (tháng đầu sau tháng cuối) → raise như reversed_date_range → hỏi lại."""
    question = "tổng chi phí quảng cáo từ tháng 11 đến tháng 8/2026"
    with pytest.raises(ValueError, match="reversed_date_range"):
        resolve_periods(PlannerTicket(question=question), False)
    client = provider(
        metric_output("query_metric", "ad_spend", ["marketing"]),
        {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"},
    )

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions
