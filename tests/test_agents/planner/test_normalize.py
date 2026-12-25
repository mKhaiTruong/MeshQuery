"""Planner: normalize_question (alias catalog) + câu held-out thật qua analyze_ticket."""

import json
import logging
from datetime import date

import pytest

from src.agents.planner import (
    PlannerTicket,
    _expand_short_years,
    _spell_out_periods,
    _validate_channel_scope,
    analyze_ticket,
    read_channel_scope,
    resolve_periods,
)
from src.agents.query_registry import CHANNEL_ALIASES
from src.agents.question_aliases import load_aliases, normalize_question
from tests.test_agents.planner.support import (
    LLM_ASKS_PERIOD,
    VERIFIER_MATCH,
    channel_run,
    is_channel_ask_back,
    llm_asks,
    metric_output,
    provider,
)

# ----- normalize_question (PLANNER_NORMALIZE, mặc định bật) — alias từ catalog/aliases.yaml, port từ exp/ontology -----


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # (1) cụm dài trước, không phân biệt hoa/thường, khoảng trắng thừa vẫn khớp
        pytest.param("Dt Doi  Soat tháng 9/2026", "doanh thu đối soát tháng 9/2026", id="case_space"),
        pytest.param("doanh thu quy gan T9/2026", "doanh thu quy gán tháng 9/2026", id="longest_first"),
        # (2) metric
        pytest.param("Google ấy, T8/26 dt quy gán dc mấy củ r?",
                     "Google ấy, tháng 8/2026 doanh thu quy gán dc mấy triệu r?", id="metric_qg_money"),
        pytest.param("roas bc với roas đs tháng 9", "ROAS báo cáo với ROAS đối soát tháng 9", id="metric_roas"),
        pytest.param("tiền QC và spend tháng 9", "chi phí quảng cáo và chi phí quảng cáo tháng 9", id="metric_spend"),
        pytest.param("tien qc thang 9 nam 2026", "chi phí quảng cáo tháng 9 năm 2026", id="metric_tien_qc_khong_dau"),
        # (3) tiền: sau số hoặc "mấy/bao nhiêu"
        pytest.param("trên 500k, 2tr, 1,5 tỉ", "trên 500 nghìn, 2 triệu, 1,5 tỷ", id="money_after_number"),
        pytest.param("được bao nhiêu củ", "được bao nhiêu triệu", id="money_after_bao_nhieu"),
        # Từ hỏi: "bao nhieu" → "bao nhiêu" vô điều kiện, chạy trước luật tiền nên "bao nhieu củ" → "bao nhiêu triệu"
        pytest.param("roas bc Q4/26 bao nhieu", "ROAS báo cáo quý 4/2026 bao nhiêu", id="bao_nhieu"),
        pytest.param("dt qg T9/26 dc bao nhieu củ", "doanh thu quy gán tháng 9/2026 dc bao nhiêu triệu",
                     id="bao_nhieu_cu"),
        # "bn" chỉ đổi khi đứng cuối vế hỏi: sau nó chỉ có tiểu từ (v / vậy / thế / nhỉ / r / rồi / ạ) rồi "?" / hết câu
        pytest.param("tiền qc T10/26 hết bn?", "chi phí quảng cáo tháng 10/2026 hết bao nhiêu?", id="bn_question_mark"),
        pytest.param("spend gg bn v?", "chi phí quảng cáo Google bao nhiêu v?", id="bn_v"),
        pytest.param("ngân sách còn bn", "ngân sách còn bao nhiêu", id="bn_end"),
        pytest.param("T10/26 tiêu hết bn rồi ạ", "tháng 10/2026 tiêu hết bao nhiêu rồi ạ", id="bn_roi_a"),
        pytest.param("spend T9/26 bn vậy? cảm ơn", "chi phí quảng cáo tháng 9/2026 bao nhiêu vậy? cảm ơn",
                     id="bn_vay_then_more"),
        pytest.param("BN thế nhỉ", "bao nhiêu thế nhỉ", id="bn_upper_chained_particles"),
        # (4) kỳ không dấu, chỉ khi có số
        pytest.param("thang 9 nam 2026", "tháng 9 năm 2026", id="thang_nam"),
        pytest.param("quy 3 và quy IV, cuoi nam", "quý 3 và quý IV, cuối năm", id="quy_cuoi_nam"),
        # "ad spend" là alias riêng (cụm dài thắng "spend") → không thành "ad chi phí quảng cáo"
        pytest.param("ad spend tháng 9/2026", "chi phí quảng cáo tháng 9/2026", id="ad_spend"),
        # (4) số đứng TRƯỚC từ kỳ không dấu
        pytest.param("6 thang cuoi nam 2026 tong dt quy gan ben google",
                     "6 tháng cuối năm 2026 tong doanh thu quy gán ben google", id="number_before_period_word"),
        # negations: thay vô điều kiện
        pytest.param("T11/26 ko tinh fb vs tt thi roas doi soat dc may?",
                     "tháng 11/2026 không tính Facebook vs tt thi ROAS đối soát dc may?", id="negation_ko_tinh"),
        pytest.param("khong gom TikTok, ngoai fb", "không gồm TikTok, ngoài Facebook", id="negation_khong_gom_ngoai"),
        # Đuôi giữ lại không dấu → có dấu để guard kênh nhận ra kênh được giữ
        pytest.param("ko tinh Google, Facebook thi giu", "không tính Google, Facebook thì giữ", id="keep_tail_thi_giu"),
        pytest.param("ko tinh gg, fb van tinh", "không tính Google, Facebook vẫn tính", id="keep_tail_van_tinh"),
        # J32 (held-out 6): "tru" giữ nguyên — "trừ gg" cạnh "ROAS báo cáo" bị LLM đọc thành phép trừ UC03
        pytest.param("roas bc t11/26 tru gg ra thi dc bn", "ROAS báo cáo tháng 11/2026 tru Google ra thi dc bao nhiêu",
                     id="j32_tru_kept"),
    ],
)
def test_normalize_question_rules(question, expected):
    """Kiểm tra từng luật thay alias của normalize_question cho ra đúng câu chuẩn."""
    assert normalize_question(question) == expected


@pytest.mark.parametrize(
    "question",
    [
        pytest.param("dt tháng 9", id="bare_dt"),  # "dt" đứng một mình đa nghĩa
        pytest.param("Doanh thu và ROAS tháng 9", id="plain_metric_words"),  # "doanh thu", "ROAS" trơn
        pytest.param("Doanh thu tt thanh toán", id="tt_untouched"),  # "tt" (thực thu / TikTok) không đổi
        pytest.param("thang này nam ngoái quy gan", id="period_word_without_number"),  # không số → giữ
        pytest.param("tr củ tỉ không có số", id="money_without_number"),  # không số → giữ
        pytest.param("Spending trên 5 trăm", id="word_boundary"),  # "spend" trong "Spending", "tr" trong "trăm"
        pytest.param("doanh thu tru chi phí", id="tru_arithmetic"),  # "tru" không bao giờ thay
        pytest.param("tru Google, tru TikTok", id="tru_before_channel"),  # kể cả khi theo sau là kênh
        pytest.param("bnb, bno", id="bn_inside_word"),  # "bn" chỉ thay khi đứng riêng
    ],
)
def test_normalize_question_keeps_ambiguous_words(question):
    """Kiểm tra từ đa nghĩa / thiếu ngữ cảnh số giữ nguyên, không bị thay."""
    assert normalize_question(question) == question


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # "bn" = "bạn", hoặc chưa hết vế hỏi → giữ "bn"; phần còn lại của câu vẫn chuẩn hóa như thường
        pytest.param("chào bn, cho mình xin spend T9/26 nhé", "chào bn, cho mình xin chi phí quảng cáo tháng 9/2026 nhé",
                     id="greeting"),
        pytest.param("bn xem giúp mình spend T9/26", "bn xem giúp mình chi phí quảng cáo tháng 9/2026", id="subject"),
        pytest.param("cảm ơn bn nha", "cảm ơn bn nha", id="then_other_word"),
        pytest.param("dt qg T9/26 dc bn củ", "doanh thu quy gán tháng 9/2026 dc bn củ", id="before_unit"),
        pytest.param("hỏi bn, chi phí T9/26", "hỏi bn, chi phí tháng 9/2026", id="before_comma"),
    ],
)
def test_normalize_question_keeps_bn_outside_question_end(question, expected):
    """Kiểm tra "bn" không đứng cuối vế hỏi (vd nghĩa "bạn") giữ nguyên, không thành "bao nhiêu"."""
    normalized = normalize_question(question)

    assert normalized == expected
    assert "bao nhiêu" not in normalized


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        pytest.param("T9/26", "tháng 9/2026", id="t_short_year"),
        pytest.param("t10/26", "tháng 10/2026", id="t_lowercase"),
        pytest.param("T09 / 2026", "tháng 9/2026", id="t_four_digit_year_spaced"),
        pytest.param("Q4/26", "quý 4/2026", id="q_short_year"),
        pytest.param("q1/2027", "quý 1/2027", id="q_four_digit_year"),
        pytest.param("T1/20 và T12/39", "tháng 1/2020 và tháng 12/2039", id="year_bounds"),
    ],
)
def test_normalize_question_expands_abbreviated_period(question, expected):
    """Kiểm tra kỳ viết tắt có năm được nở thành "tháng M/YYYY" / "quý Q/YYYY"."""
    assert normalize_question(question) == expected


@pytest.mark.parametrize(
    "question",
    [
        pytest.param("T9/99", id="year_outside_20_39"),  # không đoán thế kỷ → giữ để guard kỳ hỏi lại
        pytest.param("T9/19", id="year_below_20"),
        pytest.param("Q5/26", id="quarter_above_4"),
        pytest.param("T10 tính Google", id="t_without_year"),  # thiếu năm: không nở
        pytest.param("T9/26/1", id="date_like"),  # giống ngày tháng → giữ
        pytest.param("PT9/26", id="inside_word"),
    ],
)
def test_normalize_question_keeps_unsure_period(question):
    """Kiểm tra kỳ viết tắt không chắc chắn giữ nguyên."""
    assert normalize_question(question) == question


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        pytest.param("cp ads t10 so voi t11.26, tru kenh gg", "chi phí quảng cáo tháng 10 so với tháng 11/2026, trừ kênh Google",
                     id="khue_2026_12_25"),
        pytest.param("t11-26", "tháng 11/2026", id="dash"),
        pytest.param("T10.2026", "tháng 10/2026", id="dot_four_digits"),
        pytest.param("thang 9.26", "tháng 9/2026", id="unaccented_word"),
        pytest.param("tháng 09-2026", "tháng 09/2026", id="word_dash_four_digits"),
        pytest.param("q3.2026", "quý 3/2026", id="quarter"),
        pytest.param("t8-t11.26", "tháng 8 đến tháng 11/2026", id="range_sharing_the_year"),
        pytest.param("tháng 8-11/2026", "tháng 8 đến tháng 11/2026", id="month_range_with_year"),  # không phải 8/2011
        pytest.param("t11.26.", "tháng 11/2026.", id="end_of_sentence"),
        pytest.param("t10.26 tr gg", "tháng 10/2026 tr Google", id="tr_after_dot_is_not_money"),
    ],
)
def test_normalize_question_reads_dot_and_dash_like_slash(question, expected):
    """"t11.26" và "t11-26" là cách gõ khác của "t11/26"."""
    assert normalize_question(question) == expected


@pytest.mark.parametrize(
    "question",
    [
        pytest.param("t8-11", id="month_range"),  # tháng 8 đến 11, không phải 8/2011
        pytest.param("tháng 10-20 triệu", id="minus_money"),
        pytest.param("tháng 10 - 20 triệu", id="minus_money_spaced"),
        pytest.param("ROAS 3.26 tháng 10", id="decimal_ratio"),
        pytest.param("ROAS trên 11.26", id="decimal_threshold"),
        pytest.param("t10.26.1", id="date_like"),
        pytest.param("quý 5.26", id="quarter_above_4"),
        pytest.param("t9.99", id="year_outside_20_39"),
        pytest.param("PT9.26", id="inside_word"),
    ],
)
def test_normalize_question_dot_and_dash_that_are_not_a_year(question):
    assert normalize_question(question) == question


def test_short_year_rule_matches_planner():
    """Kiểm tra luật năm 2 chữ số của normalize trùng planner._short_year (20–39) cho mọi NN."""
    from src.agents.planner import _short_year
    from src.agents.question_aliases import short_year

    assert all(short_year(f"{value:02d}") == _short_year(f"{value:02d}") for value in range(100))


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # "k" ngay sau số tiền → "nghìn" (dính hoặc cách)
        pytest.param("trên 500k", "trên 500 nghìn", id="money_glued"),
        pytest.param("trên 500 k", "trên 500 nghìn", id="money_spaced"),
        pytest.param("dưới 1,5K thì sao", "dưới 1,5 nghìn thì sao", id="money_decimal_upper"),
        # "k" sau một kỳ → "không" (kể cả kỳ đã được nở / chuẩn hóa trước)
        pytest.param("T10 k tính gg", "T10 không tính Google", id="after_T"),
        pytest.param("T10/26 k tính fb", "tháng 10/2026 không tính Facebook", id="after_T_year"),
        pytest.param("tháng 10 k có Google", "tháng 10 không có Google", id="after_thang"),
        pytest.param("thang 10 k tinh gg", "tháng 10 không tinh Google", id="after_unaccented_thang"),
        pytest.param("quý 2 k gồm fb", "quý 2 không gồm Facebook", id="after_quy"),
        pytest.param("năm 2026 k tính tt", "năm 2026 không tính tt", id="after_nam"),
        # "k" không có số đi kèm → "không"
        pytest.param("k có Google thì sao", "không có Google thì sao", id="no_number_start"),
        # Chưa rõ tháng hay tuần → app hỏi; chọn xong thì "k" đọc như câu gõ đủ chữ
        pytest.param("9/2026 k tính gg\nTháng 9/2026", "tháng 9/2026 không tính Google", id="after_month_picked_from_a_chip"),
        pytest.param("spend tháng 9/2026, k tính gg", "chi phí quảng cáo tháng 9/2026, không tính Google",
                     id="no_number_comma"),
    ],
)
def test_normalize_question_k_rule(question, expected):
    """Kiểm tra chữ "k": sau số tiền → "nghìn"; sau kỳ hoặc không có số → "không"."""
    assert normalize_question(question) == expected


@pytest.mark.parametrize(
    "question",
    [
        pytest.param("T10 dc mấy k", id="after_may"),  # "mấy k" = mấy nghìn hay "mấy không"? → giữ
        pytest.param("T10k tính Google", id="glued_to_period"),  # dính liền "T10": kỳ hay 10 nghìn? → giữ
        pytest.param("ok, 5kg", id="inside_word"),  # "k" trong từ không phải chữ "k"
    ],
)
def test_normalize_question_k_rule_keeps_ambiguous(question):
    """Kiểm tra chữ "k" mơ hồ giữ nguyên để guard phía sau tự hỏi lại."""
    assert normalize_question(question) == question


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # K16, K17 (held-out 7): LLM / verifier thấy tên kênh hiển thị, không phải hỏi "gg là kênh nào"
        pytest.param("không tính gg", "không tính Google", id="gg"),
        pytest.param("chi phí gg ads tháng 9/2026", "chi phí Google tháng 9/2026", id="gg_ads_longest_first"),
        pytest.param("GOOGLE ADS, Fb Ads và META", "Google, Facebook và Facebook", id="case_insensitive"),
        pytest.param("chỉ tiktok ads, bỏ e-mail và mail", "chỉ TikTok, bỏ Email và Email", id="tiktok_email"),
    ],
)
def test_normalize_question_channel_rule(question, expected):
    """Kiểm tra alias kênh thành tên hiển thị viết hoa, cụm dài ("gg ads") thay trước "gg"."""
    assert normalize_question(question) == expected


@pytest.mark.parametrize(
    "question",
    [
        pytest.param("doanh thu email tháng 9/2026", id="email_canonical"),  # tên catalog, không phải alias → giữ
        pytest.param("doanh thu tt tháng 9/2026", id="tt_not_channel"),  # "tt" không phải alias kênh
        pytest.param("gmail, ggads, fbx, metadata", id="inside_word"),  # có ranh giới từ
    ],
)
def test_normalize_question_channel_rule_keeps(question):
    """Kiểm tra từ không phải alias kênh (hoặc alias nằm trong từ khác) giữ nguyên."""
    assert normalize_question(question) == question


@pytest.mark.parametrize(
    ("question", "excluded"),
    [
        pytest.param("Chi phí quảng cáo tháng 9/2026 không tính gg", "google", id="gg"),
        pytest.param("Chi phí quảng cáo tháng 9/2026 không tính fb ads", "facebook", id="fb_ads"),
    ],
)
def test_channel_guards_accept_display_name_after_normalize(question, excluded):
    """Kiểm tra guard kênh vẫn đọc được tên viết hoa ("Google") sau khi normalize thay alias."""
    normalized = normalize_question(question)

    assert read_channel_scope(normalized, frozenset(CHANNEL_ALIASES)) == (set(), {excluded})
    assert _validate_channel_scope(normalized, None, [excluded])
    assert not _validate_channel_scope(normalized, None, [])


def test_channel_aliases_match_query_registry():
    """Kiểm tra bảng kênh của aliases.yaml trùng query_registry.CHANNEL_ALIASES (guard kênh đọc bảng đó)."""
    assert dict(load_aliases().channels) == dict(CHANNEL_ALIASES)


NORMALIZE_QUESTION = "tiền ads Google thang 9 nam 2026"


def _google_ad_spend_client():
    return provider(
        metric_output("query_metric", "ad_spend", ["marketing"], channels=["google"]),
        {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"},
    )


async def test_normalize_off_sends_original_question(monkeypatch):
    """Kiểm tra cờ PLANNER_NORMALIZE=0: LLM nhận câu gốc, không đổi gì."""
    monkeypatch.setenv("PLANNER_NORMALIZE", "0")
    client = _google_ad_spend_client()

    await analyze_ticket(PlannerTicket(question=NORMALIZE_QUESTION), llm=client)

    assert json.loads(client.ainvoke.await_args_list[0].args[0][-1].content)["question"] == NORMALIZE_QUESTION


@pytest.mark.parametrize("flag", [None, "1"])
async def test_normalize_on_by_default_feeds_llm_regex_and_verifier(monkeypatch, flag):
    """Kiểm tra cờ mặc định / bật: classifier + verifier nhận câu chuẩn hóa, regex đọc được kỳ → ready."""
    if flag is None:
        monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    else:
        monkeypatch.setenv("PLANNER_NORMALIZE", flag)
    client = _google_ad_spend_client()
    ticket = PlannerTicket(question=NORMALIZE_QUESTION)

    run = await analyze_ticket(ticket, llm=client)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.proposed is None
    assert run.analysis.filters.channels == ["google"]
    assert (run.analysis.filters.period_start, run.analysis.filters.period_end) == (date(2026, 9, 1), date(2026, 10, 1))
    assert client.ainvoke.await_count == 2  # classifier + verifier
    normalized = "chi phí quảng cáo Google tháng 9 năm 2026"
    assert json.loads(client.ainvoke.await_args_list[0].args[0][-1].content)["question"] == normalized
    assert json.loads(client.ainvoke.await_args_list[1].args[0][-1].content)["question"] == normalized
    assert ticket.question == NORMALIZE_QUESTION  # câu gốc giữ nguyên cho hiển thị / log


async def test_normalize_then_expand_short_year(monkeypatch):
    """Kiểm tra thứ tự: normalize trước ("nam 26" → "năm 26") rồi mới nở năm ngắn → "năm 2026"."""
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    client = _google_ad_spend_client()

    await analyze_ticket(PlannerTicket(question="tiền ads Google thang 9 nam 26"), llm=client)

    sent = json.loads(client.ainvoke.await_args_list[0].args[0][-1].content)["question"]
    assert sent == "chi phí quảng cáo Google tháng 9 năm 2026"


async def test_llm_channel_alias_accepted_after_normalize(monkeypatch):
    """Kiểm tra LLM chép alias "gg" dù câu đã thành "Google" → đổi về "google", không báo unmentioned_channel."""
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    client = provider(
        metric_output("query_metric", "ad_spend", ["marketing"], channels=["gg"]),
        {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"},
    )

    run = await analyze_ticket(PlannerTicket(question="Chi phí quảng cáo tháng 10/2026 chỉ lấy kênh gg"), llm=client)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.filters.channels == ["google"]


async def test_unaccented_keep_tail_with_llm_excluding_both_asks_back(monkeypatch):
    """Kiểm tra "ko tinh Google, Facebook thi giu" + LLM loại cả hai → hỏi lại (đuôi giữ lại được chuẩn hóa có dấu)."""
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    run = await channel_run("Chi phí quảng cáo tháng 10/2026 ko tinh Google, Facebook thi giu", "ad_spend",
                             ["marketing"], None, "chi phí quảng cáo", exclude_channels=["google", "facebook"])

    assert run.analysis.status == "needs_clarification"
    assert is_channel_ask_back(run.analysis.suggestions)


# ----- Câu held-out thật (H02 H06 H12 H22 J18): đi đúng đường analyze_ticket tiền xử lý trước khi đọc kỳ -----


def _preprocessed_ticket(question: str) -> PlannerTicket:
    """Return the ticket analyze_ticket hands to the period parser (normalize_question, then _expand_short_years)."""
    return PlannerTicket(question=_expand_short_years(normalize_question(question)))


@pytest.mark.parametrize(
    ("question", "start", "end"),
    [
        pytest.param(
            "Cho chị xin tổng doanh thu quy gán của Facebook trong hai tháng 9 và 10 năm 2026.",
            date(2026, 9, 1),
            date(2026, 11, 1),
            id="H02",
        ),
        pytest.param(
            "ROAS báo cáo của Facebook biến động ra sao qua các tháng 8, 9, 10 và 11 năm 2026?",
            date(2026, 8, 1),
            date(2026, 12, 1),
            id="H06",
        ),
        pytest.param("xin số dt quy gán email T11.2026", date(2026, 11, 1), date(2026, 12, 1), id="H12"),
        pytest.param(
            "Tiền ads email tháng 8 tới hết tháng 10/2026 tổng thiệt hại mấy củ rồi mn?",
            date(2026, 8, 1),
            date(2026, 11, 1),
            id="H22",
        ),
        pytest.param(
            "Tính từ đầu quý IV/2026 đến hết tháng 11 thì ROAS báo cáo bên Email đạt bao nhiêu?",
            date(2026, 10, 1),
            date(2026, 12, 1),
            id="J18",
        ),
    ],
)
def test_resolve_periods_reads_spelled_out_held_out_periods(question, start, end):
    """Kiểm tra 5 câu held-out (trên develop ra (None, None)) nay đọc ra đúng 1 kỳ chính, không kỳ đối chiếu."""
    assert resolve_periods(_preprocessed_ticket(question), False) == ((start, end), None)


def test_resolve_periods_still_rejects_non_contiguous_month_list():
    """Kiểm tra đối chứng: "tháng 8 và 10" sau khi viết lại vẫn bị báo non_contiguous_periods (không cộng tháng rời)."""
    ticket = _preprocessed_ticket("Tổng chi phí quảng cáo tháng 8 và 10 năm 2026")

    assert ticket.question == "Tổng chi phí quảng cáo tháng 8/2026 và tháng 10/2026"
    with pytest.raises(ValueError, match="non_contiguous_periods"):
        resolve_periods(ticket, False)


def test_resolve_periods_ignores_number_after_full_month():
    """Kiểm tra đối chứng: số "10" sau "tháng 9/2026 và" không phải tháng → chỉ ra tháng 9."""
    ticket = _preprocessed_ticket("ROAS tháng 9/2026 và 10 kênh")

    assert resolve_periods(ticket, False) == ((date(2026, 9, 1), date(2026, 10, 1)), None)


def test_mid_month_range_is_not_rewritten_into_full_month_range():
    """Kiểm tra lỗi gốc #142: "giữa tháng 8 tới …" không bị chèn "từ" (tách "giữa" khỏi "tháng")."""
    question = "Tiền ads email giữa tháng 8 tới hết tháng 10/2026"
    assert _spell_out_periods(question) == question


@pytest.mark.parametrize(
    "question",
    [pytest.param("Tiền ads email từ giữa tháng 8 tới hết tháng 10/2026 tổng bao nhiêu?", id="giua_t8_range")],
)
def test_partial_month_range_reads_no_main_period(question):
    """Kiểm tra "giữa tháng 8 tới …" không ra kỳ từ ngày 1/8 → (None, None), luồng hỏi lại kỳ như develop."""
    assert resolve_periods(_preprocessed_ticket(question), False) == (None, None)


_POLARITY_TRU_QUESTION = "roas bc t11/26 tru gg ra thi dc bn"


def _roas_bc_output(**filters) -> dict:
    """Return a ready query_metric reported_roas answer for 11/2026 with the given channel filters."""
    return {
        "status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["reported_roas"],
        "filters": {"period_start": "2026-11-01", "period_end": "2026-12-01", **filters}, "suggestions": [],
    }


async def test_ascii_tru_with_included_channel_drops_proposal_keeps_chips(monkeypatch, caplog):
    """Kiểm tra "tru gg ra" mà LLM điền channels=["gg"] (ngược chiều) → không proposal, vẫn có chip loại Google."""
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    client = provider(_roas_bc_output(channels=["gg"]))
    with caplog.at_level(logging.INFO, logger="ai20k.planner"):
        run = await analyze_ticket(PlannerTicket(question=_POLARITY_TRU_QUESTION), llm=client)

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.proposed is None
    assert "Không tính Google" in run.analysis.suggestions
    assert "planner_proposal_dropped reason=channel_polarity" in caplog.text
    assert client.ainvoke.await_count == 1  # không có ứng viên → không gọi verifier


async def test_negated_channel_kept_as_included_drops_proposal(caplog):
    """Kiểm tra "đừng lấy email" mà LLM điền channels=["email"] → không proposal (ngược chiều nguy hiểm hơn hỏi lại)."""
    output = {
        "status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
        "filters": {"period_start": "2026-10-01", "period_end": "2026-11-01", "channels": ["email"]},
        "suggestions": [],
    }
    with caplog.at_level(logging.INFO, logger="ai20k.planner"):
        run = await analyze_ticket(
            PlannerTicket(question="Chi phí tháng 10/2026 đừng lấy email"), llm=provider(output, VERIFIER_MATCH),
        )

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.proposed is None
    assert "planner_proposal_dropped reason=channel_polarity" in caplog.text


async def test_ascii_tru_with_excluded_channel_keeps_right_way_proposal(monkeypatch):
    """Đối chứng: "tru gg ra" mà LLM điền exclude_channels=["gg"] (đúng chiều) → vẫn hỏi lại kèm proposal loại Google."""
    monkeypatch.delenv("PLANNER_NORMALIZE", raising=False)
    client = provider(
        _roas_bc_output(exclude_channels=["gg"]), {"verdict": "match", "metric": "reported_roas", "quote": "roas bc"},
    )
    run = await analyze_ticket(PlannerTicket(question=_POLARITY_TRU_QUESTION), llm=client)

    assert run.analysis.status == "needs_clarification"
    proposed = run.analysis.proposed
    assert proposed is not None
    assert (proposed.status, proposed.intent, proposed.metrics) == ("ready", "query_metric", ["reported_roas"])
    assert (proposed.filters.channels, proposed.filters.exclude_channels) == (None, ["google"])


@pytest.mark.real_coverage
async def test_full_slots_while_llm_asks_back_carry_ready_proposal():
    """Kiểm tra đủ metric + kỳ mà LLM vẫn hỏi lại → giữ lời LLM, kèm proposal READY dựng từ slot code đọc."""
    question = "Chi phí quảng cáo là bao nhiêu?\nTháng 11/2026"
    client = provider(llm_asks("ad_spend"), {"verdict": "match", "metric": "ad_spend", "quote": None})
    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions == LLM_ASKS_PERIOD["suggestions"]
    proposed = run.analysis.proposed
    assert (proposed.status, proposed.intent, proposed.metrics) == ("ready", "query_metric", ["ad_spend"])
    assert (proposed.filters.period_start, proposed.filters.period_end) == (date(2026, 11, 1), date(2026, 12, 1))
    assert (proposed.filters.grain, proposed.filters.channels, proposed.filters.exclude_channels) == ("month", None, None)
    assert client.ainvoke.await_count == 2  # classifier + verifier của luồng #124, không thêm lượt LLM nào


@pytest.mark.real_coverage
async def test_invalid_slot_candidate_keeps_old_ask_back():
    """Kiểm tra ứng viên không hợp lệ (kỳ ngoài coverage) → không proposal, không gọi verifier, giữ lời LLM."""
    question = "Chi phí quảng cáo là bao nhiêu?\nTháng 12/2026"
    client = provider(llm_asks("ad_spend"))
    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.suggestions == LLM_ASKS_PERIOD["suggestions"]
    assert run.analysis.proposed is None
    assert client.ainvoke.await_count == 1
