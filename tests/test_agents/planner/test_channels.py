"""Planner: phạm vi kênh (mệnh đề kênh, alias, loại trừ, kênh không có) + ứng viên đề xuất #120."""

import json
import logging
from datetime import date

import pytest

from src.agents import planner, planner_validation
from src.agents.planner import (
    PlannerAnalysis,
    PlannerTicket,
    _validate_channel_scope,
    analyze_ticket,
    read_channel_scope,
    unavailable_channels,
)
from src.agents.query_registry import canonical_channel
from tests.test_agents.planner.support import (
    PROPOSAL_OUTPUT,
    PROPOSAL_QUESTION,
    VERIFIER_MATCH,
    is_channel_ask_back,
    provider,
)


@pytest.mark.parametrize(
    ("scope", "channels", "excluded"),
    [
        ("không tính Facebook và TikTok", None, ["facebook", "tiktok"]),
        ("chỉ Facebook", ["facebook"], None),
    ],
)
async def test_roas_gap_with_explicit_channel_scope(ready, scope, channels, excluded):
    ready["filters"].update(channels=channels, exclude_channels=excluded)
    run = await analyze_ticket(
        PlannerTicket(question=f"Tháng 10/2026, phân tích ROAS gap, {scope}."), llm=provider(ready)
    )
    assert run.analysis.status == "ready"
    assert run.analysis.filters.channels == channels
    assert run.analysis.filters.exclude_channels == excluded


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # A bare "trừ" with no channel or name after it is arithmetic, not a channel clause.
        ("Doanh thu đối soát đã trừ đơn hoàn hủy, tháng 3/2026 so với tháng 2/2026.", (set(), set())),
        ("Doanh thu Sales đã trừ đơn hoàn hủy tháng 3/2026, chỉ TikTok.", ({"tiktok"}, set())),
        ("Doanh thu đã trừ đơn hủy, tháng 3/2026 so với tháng 2/2026.", (set(), set())),
        ("Doanh thu đối soát tháng 3/2026 đã trừ hoàn tiền.", (set(), set())),
        ("Tháng 4/2026, ROAS gap, trừ MySpace.", (set(), set())),  # no "kênh" label: plain text
        # Other text after a channel ends the list instead of making it uncertain.
        ("Tháng 3/2026, ROAS gap, chỉ Google, ngưỡng 70%?", ({"google"}, set())),
        ("Trên Facebook, chi phí quảng cáo tháng 6/2026 tăng hay giảm so với tháng 5/2026?", ({"facebook"}, set())),
        ("Tháng 3/2026, chỉ TikTok, ROAS gap?", ({"tiktok"}, set())),
        ("Tháng 3/2026, chỉ TikTok, chi phí?", ({"tiktok"}, set())),
        ("Tháng 4/2026, ROAS gap, loại trừ Facebook, MySpace.", (set(), {"facebook"})),  # comma, no "kênh"
        # Real exclusions are unchanged.
        ("So sánh ad_spend tháng 3/2026 với tháng 4/2026, trừ Google.", (set(), {"google"})),
        ("Chỉ Facebook và TikTok, trừ Google. Tháng 4/2026, ROAS gap.", ({"facebook", "tiktok"}, {"google"})),
        ("Tháng 4/2026, ROAS gap, tất cả các kênh trừ Email.", (set(), {"email"})),
        # Unknown channels ("và" with a real channel, or a "kênh" label) and hedges stay uncertain.
        ("Tháng 4/2026, ROAS gap, trừ kênh Zalo.", None),
        ("Tháng 4/2026, ROAS gap, chỉ TikTok và Zalo.", None),
        ("Tháng 4/2026, ROAS gap, chỉ TikTok, và Zalo.", None),
        ("Tháng 4/2026, ROAS gap, loại trừ Facebook, kênh MySpace.", None),
        ("Tháng 4/2026, ROAS gap, chỉ Facebook hoặc TikTok.", None),
        ("Tháng 4/2026, ROAS gap, chỉ TikTok hoặc Zalo.", None),
    ],
)
def test_read_channel_scope(question, expected):
    assert read_channel_scope(question) == expected


async def test_channel_clause_followed_by_threshold_is_ready(ready):
    # Was needs_clarification: ", ngưỡng 70%" after the channel made the scope "uncertain".
    ready["filters"].update(channels=["Google"])
    run = await analyze_ticket(
        PlannerTicket(question="Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp, chỉ Google, ngưỡng 70%?"),
        llm=provider(ready),
    )
    assert run.analysis.status == "ready"
    assert run.analysis.filters.channels == ["google"]
    assert run.analysis.filters.low_ratio == 0.7


@pytest.mark.parametrize(("alias", "written"), [("gg", "gg"), ("Meta", "Meta"), ("GG Ads", "GG Ads")])
async def test_include_channel_alias_becomes_catalog_name(ready, alias, written):
    # Was channels=["gg"]: SQL lọc chuỗi "gg" nên ra 0 dòng.
    ready["filters"].update(channels=[written])
    run = await analyze_ticket(
        PlannerTicket(question=f"Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp, chỉ lấy {alias}?"),
        llm=provider(ready),
    )
    assert run.analysis.status == "ready"
    assert run.analysis.filters.channels == [canonical_channel(alias)]


async def test_include_alias_and_excluded_same_channel_asks_back(ready):
    # "gg" và "google" là cùng một kênh: sau khi đổi alias, hai danh sách trùng nhau.
    ready["filters"].update(channels=["gg"], exclude_channels=["google"])
    run = await analyze_ticket(
        PlannerTicket(question="Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp, chỉ gg, trừ Google?"),
        llm=provider(ready),
    )
    assert run.analysis.status == "needs_clarification"


@pytest.mark.parametrize(
    "question",
    [
        "dt đs T10/26 của tt",  # held-out K04: từng ra số toàn kênh
        "Chi phí quảng cáo tháng 10/2026, chỉ tt",
        "TT tháng 10/2026 là bao nhiêu?",
    ],
)
async def test_bare_tt_asks_to_spell_out_tiktok(question):
    analysis = {"status": "ready", "intent": "query_metric", "metrics": ["ad_spend"], "domains": ["marketing"]}
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(analysis))
    assert run.analysis.status == "needs_clarification"
    assert any('"TikTok"' in suggestion for suggestion in run.analysis.suggestions)


def test_tt_is_no_longer_a_tiktok_alias():
    from src.agents.planner import _AMBIGUOUS_TT

    assert canonical_channel("tt") == "tt"
    assert read_channel_scope("Chi phí tháng 10/2026, chỉ TikTok") == ({"tiktok"}, set())
    # "tt" nằm trong từ khác ("attributed") không phải "tt" đứng riêng.
    assert _AMBIGUOUS_TT.search("attributed_revenue tháng 10/2026") is None


@pytest.mark.parametrize(
    "question",
    [
        "Chi phí quảng cáo ben gg tháng 10/2026",  # held-out K01: từng lọt guard
        "chi phí fb tháng 9/2026",
        "Chi phí quảng cáo Meta tháng 9/2026",
    ],
)
async def test_alias_dropped_by_llm_asks_back(question):
    # LLM trả channels null dù câu có nhắc kênh qua alias → không được ra số toàn kênh.
    analysis = {"status": "ready", "intent": "query_metric", "metrics": ["ad_spend"], "domains": ["marketing"]}
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(analysis))
    assert run.analysis.status == "needs_clarification"
    assert read_channel_scope(question) is None


KEEP_TAIL_QUESTIONS = [
    "Chi phí tháng 9/2026, không tính Google, Facebook thì giữ",
    "Chi phí tháng 9/2026, không tính Google, Facebook vẫn tính",
    "Chi phí tháng 9/2026, không tính Google, Facebook để nguyên",
    "Chi phí tháng 9/2026, không tính Google và Facebook thì giữ",
    "Chi phí tháng 9/2026, không tính Google và Facebook vẫn tính",
    "Chi phi thang 9/2026, khong tinh Google, Facebook van tinh",
    "Chi phí tháng 9/2026, không tính Google, còn Facebook thì giữ nguyên",
]
EXCLUDE_ALL_QUESTIONS = [
    ("Chi phí tháng 9/2026, không tính Google, Facebook", ["google", "facebook"]),
    ("Chi phí tháng 9/2026, không tính Google và Facebook", ["google", "facebook"]),
    ("Chi phí tháng 9/2026, không tính Google, Facebook và TikTok", ["google", "facebook", "tiktok"]),
]


@pytest.mark.parametrize("question", KEEP_TAIL_QUESTIONS)
def test_exclude_list_with_keep_tail_asks_back(question):
    # Kênh nối "," / "và" có đuôi giữ lại → không được gộp vào exclude, phải hỏi lại.
    assert read_channel_scope(question) is None


@pytest.mark.parametrize("question", KEEP_TAIL_QUESTIONS)
def test_keep_tail_rejects_llm_exclude_at_guard(question):
    # Mức guard: LLM đọc nhầm thành loại cả 2 kênh → fallback cũng không được chấp nhận.
    assert _validate_channel_scope(question, None, ["google", "facebook"]) is False


@pytest.mark.parametrize(("question", "excluded"), EXCLUDE_ALL_QUESTIONS)
def test_exclude_list_without_keep_tail_still_excludes_all(question, excluded):
    assert read_channel_scope(question) == (set(), set(excluded))
    assert _validate_channel_scope(question, None, excluded) is True


def test_alias_stated_in_a_clause_still_reads():
    assert read_channel_scope("Chi phí kênh fb tháng 9/2026", frozenset({"fb"})) == ({"fb"}, set())
    assert read_channel_scope("Chi phí tháng 9/2026, chỉ lấy GG Ads", frozenset({"gg ads"})) == ({"gg ads"}, set())


@pytest.mark.parametrize(
    ("question", "written", "expected"),
    [
        ("Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp, chỉ lấy fb ads?", "fb ads", "facebook"),
        ("Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp, chỉ lấy Facebook Ads?",
         "Facebook Ads", "facebook"),
        ("Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp, chỉ lấy TikTok Ads?",
         "TikTok Ads", "tiktok"),
        ("Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp, chỉ lấy mail?", "mail", "email"),
        ("Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp, chỉ lấy e-mail?", "e-mail", "email"),
    ],
)
async def test_new_channel_aliases_become_catalog_name(ready, question, written, expected):
    ready["filters"].update(channels=[written])
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(ready))
    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.filters.channels == [expected]


@pytest.mark.parametrize("alias", ["fb ads", "Facebook Ads", "TikTok Ads", "mail", "e-mail"])
def test_new_alias_dropped_by_llm_is_still_mentioned(alias):
    assert read_channel_scope(f"Chi phí {alias} tháng 9/2026") is None


@pytest.mark.parametrize(
    ("question", "named"),
    [
        ("Chi phí quảng cáo ig tháng 10/2026", "ig"),
        ("Chi phí quảng cáo Insta tháng 10/2026", "Insta"),
        ("ROAS gap tháng 10/2026, chỉ Instagram", "Instagram"),
        ("Chi phí Twitter tháng 10/2026", "Twitter"),
        ("Chi phí kênh X tháng 10/2026", "X"),
        ("Chi phí trên Threads tháng 10/2026", "Threads"),
        ("Doanh thu YouTube tháng 10/2026", "YouTube"),
        ("Chi phí yt tháng 10/2026", "yt"),
        ("Doanh thu Zalo tháng 10/2026", "Zalo"),
        ("Doanh thu đối soát Shopee tháng 10/2026", "Shopee"),
        ("Tháng 10/2026, ROAS gap, trừ kênh Zalo", "Zalo"),  # loại trừ cũng tính là nhắc kênh
    ],
)
async def test_unavailable_channel_is_unsupported(ready, question, named):
    # LLM vẫn trả ready (vd map ig → facebook) nhưng Planner không được ra số.
    ready["filters"].update(channels=["facebook"])
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(ready))
    assert run.analysis.status == "unsupported"
    assert run.analysis.unsupported_message == (
        f"Chưa có dữ liệu kênh {named}. Dữ liệu hiện có: Facebook, Google, TikTok, Email."
    )
    assert run.analysis.suggestions == []


async def test_unsupported_message_survives_invalid_llm_output():
    # Output LLM sai hợp đồng (unsupported mà vẫn có metrics) không được che mất lý do kênh.
    llm = provider({"status": "unsupported", "metrics": ["ad_spend"], "domains": ["marketing"]})
    run = await analyze_ticket(PlannerTicket(question="Chi phí Instagram tháng 10/2026"), llm=llm)
    assert run.analysis.unsupported_message.startswith("Chưa có dữ liệu kênh Instagram. ")


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Chi phí Instagram và zalo, ZALO tháng 10/2026", ["Instagram", "zalo"]),  # theo thứ tự, bỏ trùng
        ("Chi phí campaign X tháng 10/2026", []),  # "x" không có từ chỉ kênh đứng trước → không phải kênh X
        ("ROAS tăng x 2 tháng 10/2026", []),
        ("Chi phí email tháng 10/2026", []),  # kênh có dữ liệu
        ("Chi phí bigtable, zalopay tháng 10/2026", []),  # chỉ khớp nguyên từ
    ],
)
def test_unavailable_channels_reader(question, expected):
    assert unavailable_channels(question) == expected


async def test_leading_channel_clause_followed_by_text_is_ready():
    # Was needs_clarification: "Trên Facebook, <rest of the question>".
    analysis = {
        "status": "ready", "intent": "compare_period", "domains": ["marketing"], "metrics": ["ad_spend"],
        "filters": {"channels": ["Facebook"]},
    }
    run = await analyze_ticket(
        PlannerTicket(question="Trên Facebook, chi phí quảng cáo tháng 6/2026 tăng hay giảm so với tháng 5/2026?"),
        llm=provider(analysis),
    )
    assert run.analysis.status == "ready"
    assert run.analysis.filters.channels == ["facebook"]
    assert (run.analysis.filters.period_start.isoformat(), run.analysis.filters.compare_start.isoformat()) == (
        "2026-06-01", "2026-05-01",
    )


async def test_arithmetic_tru_is_not_a_channel_clause():
    # Was needs_clarification: "trừ đơn hoàn hủy" read as an exclusion without a known channel.
    analysis = {"status": "ready", "intent": "compare_period", "domains": ["sales"], "metrics": ["reconciled_revenue"]}
    run = await analyze_ticket(
        PlannerTicket(question="Doanh thu đối soát đã trừ đơn hoàn hủy, tháng 3/2026 so với tháng 2/2026."),
        llm=provider(analysis),
    )
    assert run.analysis.status == "ready"
    assert run.analysis.filters.channels is None
    assert run.analysis.filters.exclude_channels is None


@pytest.mark.parametrize(
    ("question", "status"),
    [
        ("Phân tích ROAS gap tháng 7/2025, chỉ TikTok.", "ready"),
        ("Tháng 7/2025, đối soát ROAS gap, bỏ Facebook và TikTok.", "ready"),
        ("Phân tích ROAS gap tháng 7/2025, chỉ TikTok, đơn từ 500k.", "unsupported"),
        ("Phân tích ROAS gap tháng 7, chỉ TikTok.", "unsupported"),
        ("Phân tích ROAS gap tháng 7/2025, loại một kênh không có trong catalog.", "unsupported"),
    ],
)
async def test_explicit_roas_gap_recovers_only_fully_recognized_requests(question, status):
    run = await analyze_ticket(PlannerTicket(question=question), llm=provider({"status": "unsupported"}))
    assert run.analysis.status == status
    if status == "ready":
        assert run.analysis.intent == "UC03"
        assert set(run.analysis.metrics) == {"reported_roas", "reconciled_roas"}
        assert run.analysis.filters.period_start.isoformat() == "2025-07-01"


@pytest.mark.parametrize(("months", "status"), [
    ("tháng 9 và tháng 10/2026", "ready"),
    ("tháng 9 và tháng 10", "needs_clarification"),
])
async def test_comparison_shared_year_preserves_exclusion(ready, months, status):
    ready.update(intent="compare_period", metrics=["reported_roas"], domains=["marketing"])
    ready["filters"] = {"exclude_channels": ["Facebook"]}
    run = await analyze_ticket(
        PlannerTicket(question=f"So sánh Reported ROAS {months}, ngoại trừ Facebook."), llm=provider(ready)
    )
    assert run.analysis.status == status
    if status == "ready":
        assert run.analysis.filters.compare_start.isoformat() == "2026-09-01"
        assert run.analysis.filters.period_start.isoformat() == "2026-10-01"
        assert run.analysis.filters.exclude_channels == ["facebook"]


async def test_metric_scope_dropped_for_non_query_intent():
    # Live 502: gpt-4.1-mini added metric_scope to rank_metric; it is dropped instead of failing.
    output = {
        "status": "ready",
        "intent": "rank_metric",
        "domains": ["marketing"],
        "metrics": ["ad_spend"],
        "filters": {"period_start": "2026-10-01", "period_end": "2026-11-01"},
        "metric_scope": "campaign",
        "suggestions": [],
    }
    run = await analyze_ticket(
        PlannerTicket(question="Top 3 chiến dịch có chi phí quảng cáo cao nhất tháng 10/2026"), llm=provider(output)
    )

    assert (run.analysis.status, run.attempts) == ("ready", 1)
    assert run.analysis.metric_scope is None
    assert (run.analysis.ranking.limit, run.analysis.ranking.direction) == (3, "desc")


@pytest.mark.parametrize(
    ("question", "intent", "channels", "excluded"),
    [
        ("Tổng chi phí quảng cáo tháng 10/2026, không tính TikTok", "query_metric", None, ["tiktok"]),
        ("Chi phí quảng cáo theo chiến dịch từ tháng 8 đến tháng 11/2026, trừ Facebook", "trend_analysis", None, ["facebook"]),
        ("Tổng chi phí quảng cáo tháng 10/2026, chỉ Facebook", "query_metric", ["facebook"], None),
    ],
)
async def test_explicit_channel_clause_fills_omitted_filters(question, intent, channels, excluded):
    # Probe miss: the LLM left both channel lists null although the question states them; the parser fills them.
    output = {
        "status": "ready",
        "intent": intent,
        "domains": ["marketing"],
        "metrics": ["ad_spend"],
        "filters": {"period_start": "2026-10-01", "period_end": "2026-11-01", "channels": None, "exclude_channels": None},
        "suggestions": [],
    }
    run = await analyze_ticket(
        PlannerTicket(question=question),
        llm=provider(output, {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"}),
    )

    assert run.analysis.status == "ready"
    assert (run.analysis.filters.channels, run.analysis.filters.exclude_channels) == (channels, excluded)


@pytest.mark.parametrize(
    "phrase",
    ["không chỉ Facebook", "chỉ Facebook hoặc TikTok", "loại trừ MySpace", "trừ Facebook, kể cả TikTok"],
)
async def test_ambiguous_channel_clause_still_asks_when_filters_omitted(ticket, ready, phrase):
    # Hedged, "hoặc", unknown or out-of-clause channels are never guessed into filters; the Planner asks back.
    ticket.question += f" Phạm vi kênh: {phrase}."
    run = await analyze_ticket(ticket, llm=provider(ready))

    assert run.analysis.status == "needs_clarification"
    assert is_channel_ask_back(run.analysis.suggestions)
    assert run.analysis.proposed is None  # UC03, không phải query_metric 1 metric → không đề xuất


# --- #120: ứng viên đề xuất khi guard không kiểm được phạm vi kênh ---


async def test_unverified_channel_scope_carries_verified_proposal():
    """Kiểm tra guard kênh fail → vẫn hỏi lại như cũ, nhưng kèm ứng viên READY theo phạm vi kênh của LLM."""
    run = await analyze_ticket(PlannerTicket(question=PROPOSAL_QUESTION), llm=provider(PROPOSAL_OUTPUT, VERIFIER_MATCH))

    assert run.analysis.status == "needs_clarification"
    # Đủ chip kể cả khi có proposal: UI chỉ hiện chip khi proposal bị bỏ (docs/api_contract.md) → không lọc (#127).
    assert run.analysis.suggestions == ["Không tính TikTok và Email", "Chỉ lấy TikTok và Email", "Tất cả kênh"]
    proposed = run.analysis.proposed
    assert (proposed.status, proposed.intent, proposed.metrics) == ("ready", "query_metric", ["ad_spend"])
    assert (proposed.filters.period_start, proposed.filters.period_end) == (date(2026, 11, 1), date(2026, 12, 1))
    assert (proposed.filters.channels, proposed.filters.exclude_channels) == (None, ["email", "tiktok"])
    # PrivateAttr: không lộ ra JSON / schema (prompt gửi LLM dựng từ schema này).
    assert "proposed" not in run.analysis.model_dump_json()
    assert "proposed" not in json.dumps(PlannerAnalysis.model_json_schema())


# _channel_scope_candidate: 3 ValueError chỉ nằm SAU guard kênh trong _validate_analysis → lượt thường dừng ở guard
# (hỏi lại), chỉ lượt dựng ứng viên (trust_channel_scope=True) mới chạm tới. Bị nuốt → không proposal, không retry.
_CANDIDATE_RAISES = [
    pytest.param({**PROPOSAL_OUTPUT, "metrics": []}, "ready_requires_intent_and_metrics", id="no_metrics"),
    pytest.param({**PROPOSAL_OUTPUT, "intent": None}, "ready_requires_intent_and_metrics", id="no_intent"),
    pytest.param({**PROPOSAL_OUTPUT, "metrics": ["ad_spend", "attributed_revenue"]}, "query_metric_invalid_metrics",
                 id="two_metrics"),
    pytest.param({**PROPOSAL_OUTPUT, "intent": "rank_metric", "metric_scope": "total"},
                 "metric_scope_requires_query_metric", id="scope_outside_query_metric"),
]
# Qua analyze_ticket, _relocate_misplaced_fields bỏ metric_scope của intent khác query_metric TRƯỚC khi validate
# → ca scope_outside_query_metric không tới được nhánh except (ứng viên rank_metric bị loại vì intent) → chỉ test mức hàm.
_CANDIDATE_RAISES_VIA_LLM = [case for case in _CANDIDATE_RAISES if case.id != "scope_outside_query_metric"]


def _analysis(output):
    """Parse an LLM payload the way analyze_ticket does (strict model → JSON text)."""
    return PlannerAnalysis.model_validate_json(json.dumps(output))


@pytest.mark.parametrize(("output", "reason"), _CANDIDATE_RAISES)
def test_candidate_revalidation_raises_only_after_channel_guard(output, reason):
    # Chốt tiền đề: lượt thường bị guard kênh chặn (hỏi lại), lượt trust_channel_scope=True mới raise đúng lý do.
    from src.agents.planner import _validate_analysis

    ticket = PlannerTicket(question=PROPOSAL_QUESTION)
    plain = _validate_analysis(_analysis(output), ticket)
    assert plain.status == "needs_clarification"
    # #127: guard kênh hỏi lại bằng chip mang giá trị thay cho lời nhắc chung.
    assert plain.suggestions == ["Không tính TikTok và Email", "Chỉ lấy TikTok và Email", "Tất cả kênh"]
    with pytest.raises(ValueError, match=f"^{reason}$"):
        _validate_analysis(_analysis(output), ticket, trust_channel_scope=True)


@pytest.mark.parametrize(("output", "reason"), _CANDIDATE_RAISES)
def test_channel_scope_candidate_swallows_post_guard_value_error(caplog, output, reason):
    # Kiểm tra _channel_scope_candidate nuốt ValueError sau guard kênh → None, log mã lỗi (khớp ^[a-z_]+$) làm detail.
    from src.agents.planner import _channel_scope_candidate

    caplog.set_level(logging.INFO, logger="ai20k.planner")

    assert _channel_scope_candidate(_analysis(output), PlannerTicket(question=PROPOSAL_QUESTION), None) is None
    assert f"planner_proposal_dropped reason=invalid_candidate detail={reason}" in caplog.text


def test_channel_scope_candidate_keeps_ready_single_metric():
    # Đối chứng happy path: output hợp lệ → ứng viên READY query_metric 1 metric, giữ kỳ + kênh loại của LLM.
    from src.agents.planner import _channel_scope_candidate

    candidate = _channel_scope_candidate(_analysis(PROPOSAL_OUTPUT), PlannerTicket(question=PROPOSAL_QUESTION), None)

    assert (candidate.status, candidate.intent, candidate.metrics) == ("ready", "query_metric", ["ad_spend"])
    assert (candidate.filters.period_start, candidate.filters.period_end) == (date(2026, 11, 1), date(2026, 12, 1))
    assert candidate.filters.exclude_channels == ["email", "tiktok"]


@pytest.mark.parametrize(("output", "reason"), _CANDIDATE_RAISES_VIA_LLM)
async def test_post_guard_error_asks_back_without_proposal_or_retry(caplog, output, reason):
    # Kiểm tra qua analyze_ticket: hỏi lại chip kênh, không proposal, LLM chỉ gọi 1 lần (không retry, không verifier).
    caplog.set_level(logging.INFO, logger="ai20k.planner")
    client = provider(output, VERIFIER_MATCH)

    run = await analyze_ticket(PlannerTicket(question=PROPOSAL_QUESTION), llm=client)

    assert run.analysis.status == "needs_clarification"
    # #127: chip kênh mang giá trị thay cho lời nhắc chung.
    assert run.analysis.suggestions == ["Không tính TikTok và Email", "Chỉ lấy TikTok và Email", "Tất cả kênh"]
    assert run.analysis.proposed is None
    assert (run.attempts, run.validation_errors) == (1, ())
    assert client.ainvoke.await_count == 1
    assert "planner_proposal_created" not in caplog.text
    assert f"planner_proposal_dropped reason=invalid_candidate detail={reason}" in caplog.text


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        pytest.param(ValueError("query_metric_invalid_metrics"), "query_metric_invalid_metrics", id="ma_loi"),
        pytest.param(ValueError("Bad Input: Chi phí email"), "ValueError", id="message_tu_do"),
        pytest.param(KeyError("metric"), "KeyError", id="co_dau_nhay"),  # str(KeyError) = "'metric'" → không khớp
        pytest.param(ValueError(""), "ValueError", id="rong"),
    ],
)
def test_safe_error_detail(exc, expected):
    # Kiểm tra chỉ message đúng dạng mã lỗi (^[a-z_]+$) được log nguyên văn, còn lại → tên class.
    from src.agents.planner import safe_error_detail

    assert safe_error_detail(exc) == expected


def test_invalid_candidate_log_hides_free_text_message(monkeypatch, caplog):
    # Kiểm tra ValueError có message tự do (dấu cách, chữ hoa — có thể chứa input người dùng) → log tên class, không log message.

    def raise_free_text(*args, **kwargs):
        raise ValueError("Bad Input: Chi phí quảng cáo email")

    monkeypatch.setattr(planner_validation, "_validate_analysis", raise_free_text)
    caplog.set_level(logging.INFO, logger="ai20k.planner")

    candidate = planner._channel_scope_candidate(_analysis(PROPOSAL_OUTPUT), PlannerTicket(question=PROPOSAL_QUESTION), None)

    assert candidate is None
    assert "planner_proposal_dropped reason=invalid_candidate detail=ValueError" in caplog.text
    assert "Bad Input" not in caplog.text


@pytest.mark.parametrize(
    "verdict",
    [
        {"verdict": "unclear", "metric": None, "quote": None},
        {"verdict": "other_metric", "metric": "attributed_revenue", "quote": "chi phí"},
    ],
)
async def test_verifier_rejection_drops_proposal(verdict):
    """Kiểm tra verifier bác ứng viên → bỏ proposal, vẫn hỏi lại bằng chip kênh mang giá trị."""
    run = await analyze_ticket(PlannerTicket(question=PROPOSAL_QUESTION), llm=provider(PROPOSAL_OUTPUT, verdict))

    assert run.analysis.status == "needs_clarification"
    # Không còn proposal → chip theo cách hiểu của LLM vẫn đứng đầu.
    assert run.analysis.suggestions == ["Không tính TikTok và Email", "Chỉ lấy TikTok và Email", "Tất cả kênh"]
    assert run.analysis.proposed is None


def _single_metric_output(metric, domains, start, end, **channel_filters):
    filters = {"period_start": start, "period_end": end, "channels": None, "exclude_channels": None}
    return {"status": "ready", "intent": "query_metric", "domains": domains, "metrics": [metric],
            "filters": {**filters, **channel_filters}, "suggestions": []}


@pytest.mark.parametrize(
    ("question", "metric", "start", "end"),
    [
        # H08 / J07 gốc chỉ nhắc 1 kênh → giờ code tự điền kênh (test_channels_llm); 2 kênh thì vẫn hỏi lại.
        pytest.param("T10/26 spend gg với fb bn v?", "ad_spend", "2026-10-01", "2026-11-01", id="H08_2_kenh"),
        pytest.param("Google, Facebook ấy, T8/26 dt quy gán dc mấy củ r?", "attributed_revenue", "2026-08-01",
                     "2026-09-01", id="J07_2_kenh"),
    ],
)
async def test_candidate_that_drops_mentioned_channel_gets_no_proposal(question, metric, start, end, caplog):
    """Kiểm tra câu nhắc kênh (Google) mà LLM bỏ mất kênh → không đề xuất (câu đề xuất sẽ thiếu cụm kênh), hỏi lại cũ."""
    client = provider(
        _single_metric_output(metric, ["marketing"], start, end),
        {"verdict": "match", "metric": metric, "quote": question},
    )
    with caplog.at_level(logging.INFO, logger="ai20k.planner"):
        run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "needs_clarification"
    assert is_channel_ask_back(run.analysis.suggestions)
    assert run.analysis.proposed is None
    assert "planner_proposal_dropped reason=channel_missing" in caplog.messages
    assert client.ainvoke.await_count == 1  # không gọi verifier cho ứng viên đã bị bỏ


async def test_candidate_keeping_mentioned_channel_is_ready():
    """Đối chứng J01: câu nhắc Facebook và LLM điền channels=[facebook] (khớp đúng tập kênh) → ready, không đề xuất."""
    question = "Chi phí chạy quảng cáo của Facebook tháng 9/2026"
    client = provider(
        _single_metric_output("ad_spend", ["marketing"], "2026-09-01", "2026-10-01", channels=["facebook"]),
        {"verdict": "match", "metric": "ad_spend", "quote": "Chi phí chạy quảng cáo"},
    )
    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.proposed is None
    assert run.analysis.filters.channels == ["facebook"]


async def test_candidate_needs_single_metric_query_metric():
    """Kiểm tra intent khác query_metric (trend) → không dựng ứng viên, không gọi verifier."""
    output = {**PROPOSAL_OUTPUT, "intent": "trend_analysis",
              "filters": {**PROPOSAL_OUTPUT["filters"], "period_start": "2026-08-01"}}
    question = "Chi phí quảng cáo theo chiến dịch từ tháng 8 đến tháng 11/2026, email với tiktok thì khỏi tính"
    client = provider(output)
    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.proposed is None
    assert client.ainvoke.await_count == 1


async def test_unverified_fallback_keeps_ready_for_intents_without_proposal():
    """Review PR #124 mục 2: fallback chưa kiểm chứng + intent không có proposal (trend) → READY như develop.

    Trước khi sửa: hỏi lại chip chung, không proposal → Manager kẹt tới hết 3 lượt rồi 409.
    """
    question = "Chi phí quảng cáo theo chiến dịch từ tháng 8 đến tháng 11/2026, bỏ phần của email với tiktok ra"
    output = {**PROPOSAL_OUTPUT, "intent": "trend_analysis",
              "filters": {**PROPOSAL_OUTPUT["filters"], "period_start": "2026-08-01"}}
    client = provider(output)
    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.filters.exclude_channels == ["email", "tiktok"]
    assert run.analysis.proposed is None
    assert client.ainvoke.await_count == 1


async def test_llm_budget_exhausted_at_proposal_verifier_keeps_clarification(monkeypatch, caplog):
    """Review PR #124 mục 3: hết LLM_DAILY_CAP đúng lượt verifier của ứng viên → bỏ proposal, vẫn hỏi lại (không 429)."""
    from src.services.llm import LLMDailyBudget

    client = provider(PROPOSAL_OUTPUT, VERIFIER_MATCH)
    client.bind = lambda **_kwargs: client
    monkeypatch.setattr(planner, "get_llm", lambda *_args, **_kwargs: client)
    monkeypatch.setattr(planner, "llm_budget", LLMDailyBudget(1))  # classifier dùng hết lượt duy nhất

    with caplog.at_level(logging.INFO, logger="ai20k.planner"):
        run = await analyze_ticket(PlannerTicket(question=PROPOSAL_QUESTION))

    assert run.analysis.status == "needs_clarification"
    assert is_channel_ask_back(run.analysis.suggestions)
    assert run.analysis.proposed is None
    assert "planner_proposal_dropped reason=llm_budget" in caplog.messages
    assert client.ainvoke.await_count == 1  # verifier bị chặn trước khi gọi LLM
