"""Planner: tin channels / exclude_channels của LLM ngoài mệnh đề kênh, 'tru' không dấu, chip kênh #127."""

import itertools
from datetime import date

import pytest

from src.agents.planner import (
    _CHANNEL_SCOPE_SUGGESTION,
    PlannerTicket,
    _channel_scope_chips,
    _llm_question,
    _parse_channel_chip,
    _read_channel_chip,
    _validate_channel_scope,
    analyze_ticket,
    read_channel_scope,
)
from src.agents.query_registry import canonical_channel
from tests.test_agents.planner.support import channel_run, is_channel_ask_back, provider

# ----- Kênh nhắc ngoài mệnh đề kênh: tin channels của LLM khi khớp đúng tập kênh câu nhắc -----

J15_QUESTION = "Quý 3 năm 2026 team Facebook với TikTok đã sử dụng bao nhiêu ngân sách quảng cáo?"
H03_QUESTION = "ROAS đối soát của Google trong quý III năm 2026 đạt bao nhiêu?"


@pytest.mark.parametrize(
    ("question", "metric", "channels", "quote", "expected", "period"),
    [
        pytest.param(J15_QUESTION, "ad_spend", ["Facebook", "TikTok"], "ngân sách quảng cáo",
                     ["facebook", "tiktok"], (date(2026, 7, 1), date(2026, 10, 1)), id="J15"),
        pytest.param(
            "6 thang cuoi nam 2026 tong dt quy gan ben google la bn v?", "attributed_revenue", ["google"],
            # Kỳ không dấu "6 thang cuoi nam 2026" đọc được nhờ normalize_question (PLANNER_NORMALIZE mặc định bật).
            "dt quy gan", ["google"], (date(2026, 7, 1), date(2027, 1, 1)), id="J17",
        ),
        pytest.param("6 tháng cuối năm 2026 tổng dt quy gán bên google là bn v?", "attributed_revenue", ["google"],
                     "dt quy gán", ["google"], (date(2026, 7, 1), date(2027, 1, 1)), id="J17_co_dau"),
    ],
)
async def test_include_only_channels_matching_question_are_ready(question, metric, channels, quote, expected, period):
    """Kiểm tra LLM điền đúng tập kênh câu nhắc → ready như develop, không đề xuất.

    "bên google" đọc được mệnh đề kênh; "team Facebook với TikTok" (J15) không đọc được nhưng khớp đúng tập kênh
    qua fallback _unverified_include_matches → vẫn ready (proposal chỉ dành cho ca guard chặn).
    """
    run = await channel_run(question, metric, ["marketing"], channels, quote)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.proposed is None
    assert run.analysis.filters.channels == expected
    assert run.analysis.filters.exclude_channels is None
    assert (run.analysis.filters.period_start, run.analysis.filters.period_end) == period


@pytest.mark.parametrize(
    ("question", "metric", "domains", "channels", "quote"),
    [
        # Bỏ trống mà câu nhắc 2 kênh: không tự điền (1 kênh thì điền, xem test_blank_channel_is_filled…).
        pytest.param(J15_QUESTION, "ad_spend", ["marketing"], None, "ngân sách quảng cáo",
                     id="J15_llm_bo_trong_kenh"),
        pytest.param("Chi phí quảng cáo tháng 10/2026 ngoài Google", "ad_spend", ["marketing"], None,
                     "chi phí quảng cáo", id="ngoai_google_bo_trong"),
        pytest.param(J15_QUESTION, "ad_spend", ["marketing"], ["Facebook"], "ngân sách quảng cáo",
                     id="J15_llm_thieu_kenh"),
        pytest.param("Chi phí quảng cáo Facebook không tính Google tháng 10/2026", "ad_spend", ["marketing"],
                     ["Facebook"], "chi phí quảng cáo", id="co_tu_loai_tru"),
        pytest.param("Chi phí quảng cáo Facebook hoặc TikTok tháng 10/2026", "ad_spend", ["marketing"],
                     ["Facebook", "TikTok"], "chi phí quảng cáo", id="co_hoac"),
        # Phủ định ngoài _EXCLUSION_PREFIX (FA của 7539a9f): LLM lại LẤY đúng kênh bị loại.
        pytest.param("Chi phí quảng cáo tháng 10/2026 ngoài Google", "ad_spend", ["marketing"],
                     ["Google"], "chi phí quảng cáo", id="ngoai_google"),
        pytest.param("Chi phí quảng cáo tháng 10/2026, Google thì thôi", "ad_spend", ["marketing"],
                     ["Google"], "chi phí quảng cáo", id="google_thi_thoi"),
        pytest.param("Chi phí quảng cáo tháng 10/2026 không gồm Google", "ad_spend", ["marketing"],
                     ["Google"], "chi phí quảng cáo", id="khong_gom_google"),
        # Kênh nối "với" một tên riêng ngoài catalog: không biết MySpace là gì → không gộp thành chỉ Facebook.
        pytest.param("Chi phí quảng cáo tháng 10/2026 team Facebook với MySpace", "ad_spend", ["marketing"],
                     ["Facebook"], "chi phí quảng cáo", id="facebook_voi_myspace"),
    ],
)
async def test_unverified_channels_that_do_not_match_still_ask_back(question, metric, domains, channels, quote):
    """Đối chứng: LLM bỏ trống / thiếu kênh, câu có từ loại trừ hoặc "hoặc" → vẫn hỏi lại kênh như cũ."""
    run = await channel_run(question, metric, domains, channels, quote)

    assert run.analysis.status == "needs_clarification"
    assert is_channel_ask_back(run.analysis.suggestions)


@pytest.mark.parametrize(
    ("question", "metric", "domains", "quote"),
    [
        pytest.param(H03_QUESTION, "reconciled_roas", ["marketing", "sales"], "ROAS đối soát", id="H03"),
        pytest.param("ROAS báo cáo Google tháng 10/2026", "reported_roas", ["marketing"], "ROAS báo cáo", id="N27"),
        pytest.param("T10/26 spend gg bn v?", "ad_spend", ["marketing"], "spend", id="H08"),
        pytest.param("Google ấy, T8/26 dt quy gán dc mấy củ r?", "attributed_revenue", ["marketing"], "dt quy gán", id="J07"),
    ],
)
async def test_blank_channel_is_filled_when_question_names_exactly_one(question, metric, domains, quote):
    """LLM bỏ trống channels nhưng câu nêu đúng 1 kênh, không phủ định → code điền (AR12 N09 N27), không hỏi lại."""
    run = await channel_run(question, metric, domains, None, quote)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.filters.channels == ["google"]


def test_unverified_include_rejects_extra_channel():
    """Đối chứng mức hàm: LLM điền thừa kênh (Google không có trong J15) → không cho qua.

    Khớp đúng tập kênh thì cho qua (ready). Qua analyze_ticket, kênh thừa không có trong câu bị chặn sớm hơn
    bởi check "unmentioned_channel".
    """

    assert _validate_channel_scope(J15_QUESTION, ["facebook", "tiktok"], None)
    assert not _validate_channel_scope(J15_QUESTION, ["facebook", "tiktok", "google"], None)
    assert not _validate_channel_scope(J15_QUESTION, ["facebook", "tiktok"], ["google"])


@pytest.mark.parametrize(
    "negation",
    [pytest.param("đừng lấy", id="dung"), pytest.param("chớ lấy", id="cho"), pytest.param("miễn tính", id="mien")],
)
def test_unverified_include_refuses_prohibited_channel(negation):
    """Kiểm tra "đừng / chớ / miễn … email" + LLM điền channels=["email"] (hiểu ngược chiều) → fallback từ chối.

    Fallback từ chối → _validate_channel_scope không cho qua → _validate_analysis hỏi lại kèm đề xuất (ca
    llm_nguoc_chieu của test_ticket_service), thay vì ra ready chỉ lấy Email.
    """
    from src.agents.planner import _unverified_include_matches

    assert not _unverified_include_matches(f"Tổng chi phí quảng cáo tháng 11/2026, {negation} email", {"email"}, None)


def test_unverified_include_accepts_plain_channel():
    """Đối chứng: "lấy email" (không phủ định) + LLM điền channels=["email"] → fallback vẫn nhận."""
    from src.agents.planner import _unverified_include_matches

    assert _unverified_include_matches("Tổng chi phí quảng cáo tháng 11/2026, lấy email", {"email"}, None)


# ----- Kênh loại ngoài mệnh đề kênh: tin exclude_channels của LLM khi mọi kênh câu nhắc đều bị phủ định -----


@pytest.mark.parametrize(
    ("question", "metric", "excluded", "quote", "expected", "period"),
    [
        pytest.param("Chi phí quảng cáo tháng 10/2026 ko tính Facebook", "ad_spend", ["Facebook"],
                     "chi phí quảng cáo", ["facebook"], (date(2026, 10, 1), date(2026, 11, 1)), id="K14"),
        pytest.param("chi phi quang cao tháng 10/2026 khong tinh tiktok", "ad_spend", ["tiktok"],
                     "chi phi quang cao", ["tiktok"], (date(2026, 10, 1), date(2026, 11, 1)), id="K15"),
        pytest.param("T9/26 ko tinh gg thi roas bc con dc may?", "reported_roas", ["gg"],
                     "roas bc", ["google"], (date(2026, 9, 1), date(2026, 10, 1)), id="K16"),
        pytest.param("Chi phí quảng cáo tháng 10/2026, bỏ phần của email với tiktok ra", "ad_spend",
                     ["email", "tiktok"], "chi phí quảng cáo", ["email", "tiktok"],
                     (date(2026, 10, 1), date(2026, 11, 1)), id="K17"),
        pytest.param("Chi phí quảng cáo tháng 10/2026 chưa gồm fb, gg", "ad_spend", ["facebook", "google"],
                     "chi phí quảng cáo", ["facebook", "google"], (date(2026, 10, 1), date(2026, 11, 1)), id="K18"),
        # J32 "tru gg ra" không còn ready: xem test_ascii_tru_before_channel_asks_back_with_proposal.
        # "kênh còn lại" là phần được giữ, không phải kênh lạ như "kênh MySpace".
        pytest.param("Ngoài TikTok thì tiền chạy ads của các kênh còn lại trong T10/26 cộng lại hết nhiêu?",
                     "ad_spend", ["tiktok"], "tiền chạy ads", ["tiktok"], (date(2026, 10, 1), date(2026, 11, 1)),
                     id="kenh_con_lai"),
        pytest.param("Ngoai TikTok thi tien chay ads cua cac kenh con lai trong T10/26 cong lai het nhieu?",
                     "ad_spend", ["tiktok"], "tien chay ads", ["tiktok"], (date(2026, 10, 1), date(2026, 11, 1)),
                     id="kenh_con_lai_khong_dau"),
    ],
)
async def test_exclude_only_channels_matching_negated_mentions_are_ready(
    question, metric, excluded, quote, expected, period,
):
    """Kiểm tra LLM chỉ điền exclude_channels đúng tập kênh câu nhắc, mọi kênh đều bị phủ định → ready như develop.

    K14–K16 ("ko tính / khong tinh / ko tinh gg") được normalize thành "không tính …" nên guard tự đọc được; các câu
    còn lại ("bỏ phần của email với tiktok ra", "chưa gồm fb, gg") khớp qua fallback
    _unverified_exclude_matches. Cả hai đều ra ready thẳng, alias ("gg") đã đổi về tên catalog, kỳ giữ đúng câu hỏi.
    """
    run = await channel_run(question, metric, ["marketing"], None, quote, exclude_channels=excluded)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.proposed is None
    assert run.analysis.filters.channels is None
    assert sorted(run.analysis.filters.exclude_channels) == sorted(expected)
    assert (run.analysis.filters.period_start, run.analysis.filters.period_end) == period


@pytest.mark.parametrize(
    ("question", "excluded"),
    [
        pytest.param("Chi phí quảng cáo tháng 10/2026 ko tính Facebook hoặc TikTok", ["Facebook", "TikTok"],
                     id="hoac"),
        pytest.param("So sánh chi phí quảng cáo Google và Facebook tháng 10/2026, ko tính Facebook",
                     ["Facebook"], id="so_sanh"),
        pytest.param("Chi phí quảng cáo tháng 10/2026, bỏ phần của email với tiktok ra", ["email"],
                     id="llm_loai_thieu"),
        pytest.param("Chi phí quảng cáo tháng 10/2026 không chỉ Google", ["Google"], id="khong_chi"),
        # Không dấu "tru" / "ko tinh": read_channel_scope không đọc được → đi vào nhánh exclude không kiểm chứng.
        pytest.param("Chi phí quảng cáo tháng 10/2026 tru Google với MySpace", ["Google"], id="ten_la"),
        pytest.param("Chi phí quảng cáo tháng 10/2026 không tính Google, Facebook thì giữ", ["Google"],
                     id="facebook_giu_llm_dung"),
        pytest.param("Chi phí quảng cáo tháng 10/2026 ko tinh Google, Facebook thi giu", ["Google", "Facebook"],
                     id="facebook_giu_llm_loai_ca_hai"),
        pytest.param("Chi phí quảng cáo Facebook tháng 10/2026 tru gg ra", ["gg"], id="vua_lay_vua_loai"),
        # Phủ định giả khi bỏ dấu: bộ → bo, trữ → tru. Không có từ loại nào → LLM loại kênh là sai.
        pytest.param("Chi phí quảng cáo tháng 10/2026 toàn bộ Facebook và TikTok", ["Facebook", "TikTok"],
                     id="toan_bo"),
        pytest.param("Chi phí quảng cáo tháng 10/2026 của bộ phận Google", ["Google"], id="bo_phan"),
        pytest.param("Chi phí quảng cáo tháng 10/2026 cho lưu trữ Google", ["Google"], id="luu_tru"),
        pytest.param("chi phi toan bo google tháng 10/2026", ["google"], id="toan_bo_khong_dau"),
        pytest.param("chi phi bo phan google tháng 10/2026", ["google"], id="bo_phan_khong_dau"),
        pytest.param("chi phi luu tru google tháng 10/2026", ["google"], id="luu_tru_khong_dau"),
        # Danh từ chen giữa từ phủ định và kênh: phủ định "thuế", không phải Google.
        pytest.param("Chi phí tháng 10/2026 không tính thuế Google", ["Google"], id="khong_tinh_thue"),
        pytest.param("Chi phí tháng 10/2026 ko tinh thue gg", ["gg"], id="ko_tinh_thue_khong_dau"),
    ],
)
async def test_unverified_exclude_that_does_not_match_still_asks_back(question, excluded):
    """Đối chứng: "hoặc", so sánh kênh, loại thiếu / thừa, "không chỉ", tên lạ, kênh được giữ → vẫn hỏi lại kênh."""
    run = await channel_run(question, "ad_spend", ["marketing"], None, "chi phí quảng cáo",
                             exclude_channels=excluded)

    assert run.analysis.status == "needs_clarification"
    assert is_channel_ask_back(run.analysis.suggestions)


def test_unverified_exclude_rejects_extra_channel():
    """Đối chứng mức hàm: LLM loại thừa Facebook (câu chỉ nhắc gg) → không cho qua.

    Khớp đúng tập kênh thì cho qua (ready). Qua analyze_ticket, kênh thừa không có trong câu bị chặn sớm hơn
    bởi check "unmentioned_channel".
    """

    assert _validate_channel_scope("Chi phí tháng 10/2026 chưa gồm gg", None, ["google"])
    assert not _validate_channel_scope("Chi phí tháng 10/2026 chưa gồm gg", None, ["google", "facebook"])


def test_unverified_exclude_requires_empty_include():
    """Đối chứng mức hàm: câu vừa lấy vừa loại (LLM điền cả channels) không đi qua nhánh exclude không kiểm chứng."""
    from src.agents.planner import _unverified_exclude_matches

    assert _unverified_exclude_matches("Chi phí tháng 10/2026 tru gg ra", set(), ["google"])
    assert not _unverified_exclude_matches("Chi phí fb tháng 10/2026 tru gg ra", {"facebook"}, ["google"])
    assert not _unverified_exclude_matches("Chi phí tháng 10/2026 tru gg ra", set(), None)


# ----- "tru" không dấu ngay trước kênh: phạm vi kênh chưa chắc → không ready, đi nhánh proposal (#124) -----

_TRU_PERIOD = (date(2026, 10, 1), date(2026, 11, 1))


@pytest.mark.parametrize(
    ("question", "named"),
    [
        pytest.param("Chi phí quảng cáo tháng 10/2026 tru Google ra", "Google", id="tru_google"),
        pytest.param("Chi phí quảng cáo tháng 10/2026 tru Facebook ra", "Facebook", id="tru_facebook"),
        pytest.param("Chi phí quảng cáo tháng 10/2026 tru gg ra", "gg", id="J32_tru_gg"),
    ],
)
@pytest.mark.parametrize("field", ["channels", "exclude_channels"])
async def test_ascii_tru_before_channel_asks_back_with_proposal(question, named, field):
    """Kiểm tra "tru <kênh>" không dấu: LLM điền channels hay exclude_channels đều không ready → hỏi lại.

    Probe: 3/12 ca LLM hiểu ngược "tru gg ra" thành channels=[google] → READY ra số chỉ kênh Google. Giờ guard
    không tin fallback nào, trả needs_clarification. Proposal chỉ giữ khi đúng chiều (exclude_channels);
    ứng viên channels=[kênh] có thể ngược chiều → bỏ proposal (reason=channel_polarity), chỉ còn chip.
    """
    channels = [named] if field == "channels" else None
    filters = {"exclude_channels": [named]} if field == "exclude_channels" else {}
    run = await channel_run(question, "ad_spend", ["marketing"], channels, "chi phí quảng cáo", **filters)

    assert run.analysis.status == "needs_clarification"
    assert is_channel_ask_back(run.analysis.suggestions)
    proposed = run.analysis.proposed
    if field == "channels":
        assert proposed is None
        return
    assert proposed is not None
    assert (proposed.status, proposed.intent, proposed.metrics) == ("ready", "query_metric", ["ad_spend"])
    assert (proposed.filters.period_start, proposed.filters.period_end) == _TRU_PERIOD
    assert proposed.filters.exclude_channels == [canonical_channel(named)]


@pytest.mark.parametrize(
    ("question", "channels", "filters"),
    [
        # Từ ghép không dấu chứa "tru" (dự trữ / lưu trữ) đứng trước kênh → không phải "trừ".
        pytest.param("du tru chi phi quang cao Google thang 10/2026", ["Google"], {}, id="du_tru"),
        pytest.param("chi phi quang cao luu tru Google thang 10/2026", ["Google"], {}, id="luu_tru_truoc_kenh"),
        pytest.param("Chi phí quảng cáo lưu trữ Google tháng 10/2026", ["Google"], {}, id="luu_tru_co_dau"),
        # "trừ" có dấu: mệnh đề kênh đọc được như cũ.
        pytest.param("Chi phí quảng cáo tháng 10/2026 trừ Google ra", None, {"exclude_channels": ["Google"]},
                     id="tru_co_dau"),
    ],
)
async def test_tru_compounds_and_accented_tru_keep_old_behaviour(question, channels, filters):
    """Đối chứng: "du tru", "lưu trữ", "trừ" có dấu không bị guard "tru" chặn → ready, không proposal."""
    run = await channel_run(question, "ad_spend", ["marketing"], channels, "chi phí quảng cáo", **filters)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.proposed is None
    assert (run.analysis.filters.period_start, run.analysis.filters.period_end) == _TRU_PERIOD


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        pytest.param("tru gg ra", True, id="tru_gg"),
        pytest.param("Tru fb ra", True, id="tru_hoa"),
        # Tối đa 2 từ đệm trong tập đóng giữa "tru" và kênh.
        pytest.param("tru kenh gg ra", True, id="dem_kenh"),
        pytest.param("tru phan gg ra", True, id="dem_phan"),
        pytest.param("tru di gg", True, id="dem_di"),
        pytest.param("tru phan cua fb ra", True, id="dem_phan_cua"),
        pytest.param("ngoai tru gg", True, id="ngoai_tru_van_proposal"),
        pytest.param("tru chi phi quang cao Google", False, id="dem_ngoai_tap"),
        pytest.param("du tru chi phi Google thang 10/2026", False, id="du_tru"),
        pytest.param("du tru Google", False, id="du_tru_truoc_kenh"),
        pytest.param("luu tru Google", False, id="luu_tru"),
        pytest.param("tich tru Google", False, id="tich_tru"),
        pytest.param("cu tru Google", False, id="cu_tru"),
        pytest.param("tru so Google", False, id="tru_so"),
        pytest.param("lưu trữ Google", False, id="luu_tru_co_dau"),
        pytest.param("trừ Google ra", False, id="tru_co_dau"),
        pytest.param("doanh thu tru chi phi", False, id="tru_khong_truoc_kenh"),
    ],
)
def test_ascii_tru_before_channel_detector(question, expected):
    """Kiểm tra mức hàm: chỉ "tru" không dấu đứng ngay trước kênh (alias gồm) mới kích hoạt."""
    from src.agents.planner import _ascii_tru_before_channel

    assert _ascii_tru_before_channel(question) is expected


# ----- #98 luồng đầy đủ: "của kênh / kênh / bên / ở kênh X" là phạm vi lấy kênh -----


@pytest.mark.parametrize(
    ("question", "llm_channels", "expected"),
    [
        pytest.param("Tổng chi phí quảng cáo của kênh Google tháng 10/2026", ["Google"], ["google"], id="issue98_cua_kenh"),
        pytest.param("chi phí quảng cáo kênh TikTok tháng 10/2026", ["TikTok"], ["tiktok"], id="kenh"),
        pytest.param("Chi phí quảng cáo bên Facebook tháng 10/2026", ["Facebook"], ["facebook"], id="ben"),
        pytest.param("Chi phí quảng cáo ở kênh Email tháng 10/2026", ["Email"], ["email"], id="o_kenh"),
    ],
)
async def test_channel_after_kenh_prefix_is_ready_end_to_end(question, llm_channels, expected):
    """Kiểm tra luồng đầy đủ (classifier + guard kênh + verifier, LLM giả): kênh sau "của kênh / kênh / bên / ở kênh" → ready.

    Trước đây guard kênh hỏi lại "Xác nhận danh sách kênh…" vì tên kênh không đứng sau từ khóa phạm vi.
    """
    client = provider(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
         "filters": {"channels": llm_channels}},
        {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"},
    )

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.filters.channels == expected
    assert client.ainvoke.await_count == 2  # verifier có chạy (và không thấy tên kênh)


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("So sánh Google và Facebook tháng 10/2026", None),  # không có từ khóa phạm vi: giữ như cũ (hỏi lại)
        ("Doanh thu từng kênh tháng 10/2026", (set(), set())),  # "kênh" không kèm tên kênh: không phải mệnh đề kênh
        ("Chi phí các kênh quảng cáo tháng 10/2026", (set(), set())),
        ("kênh Google và kênh Zalo tháng 10/2026", None),  # kênh lạ nối bằng "và" vẫn mơ hồ
    ],
)
def test_kenh_prefix_does_not_loosen_uncertain_scopes(question, expected):
    """Kiểm tra từ khóa mới không nới các ca mơ hồ cũ và không biến chữ "kênh" chung chung thành mệnh đề kênh."""
    assert read_channel_scope(question) == expected


async def test_compare_two_channels_without_scope_word_still_asks_back():
    """Kiểm tra "So sánh Google và Facebook tháng 10/2026" end-to-end vẫn hỏi lại danh sách kênh như trước."""
    client = provider(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
         "filters": {"channels": ["Google", "Facebook"]}},
    )

    run = await analyze_ticket(PlannerTicket(question="So sánh Google và Facebook tháng 10/2026"), llm=client)

    assert run.analysis.status == "needs_clarification"
    assert is_channel_ask_back(run.analysis.suggestions)


# ----- Chip kênh mang giá trị (#127): bấm chip → Planner đọc ra phạm vi kênh, không hỏi lại kênh -----

_CATALOG_DISPLAY = {"google": "Google", "facebook": "Facebook", "tiktok": "TikTok", "email": "Email"}
_CHANNEL_COMBOS = [
    combo for size in (1, 2, 3) for combo in itertools.combinations(_CATALOG_DISPLAY, size)
]


@pytest.mark.parametrize("llm_reading", [False, True], ids=["no_llm_slot", "llm_slot"])
@pytest.mark.parametrize("combo", _CHANNEL_COMBOS, ids=lambda combo: "+".join(combo))
def test_every_generated_chip_reads_back(combo, llm_reading):
    """Kiểm tra round-trip: mọi chip sinh ra với 1, 2, 3 kênh đều được đọc lại đúng tập kênh."""
    names = [_CATALOG_DISPLAY[code] for code in combo]
    question = f"Chi phí quảng cáo tháng 10/2026 của {', '.join(names)}"
    channels = [names[0]] if llm_reading else None

    chips = _channel_scope_chips(question, channels, None)

    expected = {(frozenset(combo), frozenset()), (frozenset(), frozenset(combo)), (frozenset(), frozenset())}
    if llm_reading:
        expected.add((frozenset({combo[0]}), frozenset()))
    parsed = [_parse_channel_chip(chip) for chip in chips]
    assert None not in parsed
    assert {(frozenset(include), frozenset(exclude)) for include, exclude in parsed} == expected
    assert len(chips) == len(set(chips)) <= 4


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        pytest.param("Chi phí quảng cáo tru gg ra", ["Chỉ lấy Google", "Không tính Google", "Tất cả kênh"],
                     id="1_channel"),
        pytest.param("Chi phí quảng cáo email với tiktok",
                     ["Chỉ lấy TikTok và Email", "Không tính TikTok và Email", "Tất cả kênh"], id="2_channels"),
        pytest.param("Chi phí quảng cáo fb, gg với email",
                     ["Chỉ lấy Google, Facebook và Email", "Không tính Google, Facebook và Email", "Tất cả kênh"],
                     id="3_channels"),
        pytest.param("Chi phí quảng cáo tháng 10/2026", [_CHANNEL_SCOPE_SUGGESTION], id="no_channel_fallback"),
    ],
)
def test_channel_chip_wording(question, expected):
    """Kiểm tra câu chữ chip: tên hiển thị catalog, nối ", " và " và "; câu không nhắc kênh → chip cũ."""
    assert _channel_scope_chips(question, None, None) == expected


@pytest.mark.parametrize(
    "line",
    [
        pytest.param("Chỉ lấy Google hoặc TikTok", id="hoac"),
        pytest.param("Chỉ lấy Zalo", id="zalo"),
        pytest.param("Không tính Google và Zalo", id="zalo_in_list"),
        pytest.param("Không tính Google và Google", id="duplicate"),
        pytest.param("Chỉ lấy Google, TikTok và Google", id="duplicate_3"),
        pytest.param("Chi phí chỉ lấy Google", id="not_whole_line_prefix"),
        pytest.param("Chỉ lấy Google tháng 10/2026", id="not_whole_line_suffix"),
        pytest.param("Chỉ lấy", id="no_channel"),
        pytest.param("Tất cả kênh Google", id="all_with_name"),
        pytest.param("tháng 10/2026", id="period_answer"),
        pytest.param("", id="empty"),
    ],
)
def test_parse_channel_chip_rejects_non_chips(line):
    """Kiểm tra dòng không đúng mẫu chip → None, để guard kênh không bị nới cho câu gõ tay mơ hồ."""
    assert _parse_channel_chip(line) is None


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        pytest.param("Chi phí quảng cáo tru gg ra\nKhông tính Google\ntháng 10/2026", (set(), {"google"}),
                     id="chip_then_period"),
        pytest.param("Chi phí quảng cáo tru gg ra\nKhông tính Google\nChỉ lấy Google\ntháng 10/2026",
                     ({"google"}, set()), id="newer_chip_wins"),
        pytest.param("Chi phí quảng cáo gg\nTất cả kênh.\nXác nhận: chi phí quảng cáo", (set(), set()),
                     id="all_channels_then_confirm"),
        pytest.param("Chỉ lấy Google", None, id="original_line_is_not_chip"),
        pytest.param("Chi phí quảng cáo gg\ntháng 10/2026", None, id="no_chip_line"),
    ],
)
def test_read_channel_chip_takes_newest_chip_line(question, expected):
    """Kiểm tra đọc chip mới nhất trong các dòng làm rõ, bỏ qua câu gốc và dòng không phải chip."""
    assert _read_channel_chip(question) == expected


@pytest.mark.parametrize(
    ("question", "channels", "excluded"),
    [
        pytest.param("Chi phí quảng cáo tru gg ra\nKhông tính Google\ntháng 10/2026", None, ["google"],
                     id="chip_then_period"),
        pytest.param("Chi phí quảng cáo tru gg ra\nKhông tính Google\nChỉ lấy Google\ntháng 10/2026",
                     ["google"], None, id="newer_chip_wins"),
        pytest.param("Chi phí quảng cáo tru gg ra\nTất cả kênh\ntháng 10/2026", None, None, id="all_channels"),
    ],
)
@pytest.mark.parametrize("field", ["channels", "exclude_channels"])
async def test_clicked_chip_stops_channel_ask_back_across_turns(question, channels, excluded, field):
    """Kiểm tra nhiều lượt: chip đã bấm vẫn có hiệu lực sau lượt hỏi kỳ → ready, kênh theo chip, kể cả khi LLM đọc ngược."""
    llm_channels = ["Google"] if field == "channels" else None
    filters = {"exclude_channels": ["google"]} if field == "exclude_channels" else {}
    run = await channel_run(question, "ad_spend", ["marketing"], llm_channels, "chi phí quảng cáo",
                             period_start="2026-10-01", period_end="2026-11-01", **filters)

    assert run.analysis.status == "ready"
    assert (run.analysis.filters.channels, run.analysis.filters.exclude_channels) == (channels, excluded)
    assert (run.analysis.filters.period_start, run.analysis.filters.period_end) == _TRU_PERIOD


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        pytest.param("Chi phí quảng cáo tháng 10/2026 tru Google ra\nKhông tính Google",
                     "Chi phí quảng cáo tháng 10/2026, không tính Google", id="exclude_chip"),
        pytest.param("Xu hướng chi phí quảng cáo từ tháng 8/2026 đến tháng 11/2026 tru Google ra\nChỉ lấy Google",
                     "Xu hướng chi phí quảng cáo từ tháng 8/2026 đến tháng 11/2026, chỉ lấy Google", id="include_chip"),
        pytest.param("Chi phí quảng cáo tru Google ra\nKhông tính Google\ntháng 10/2026",
                     "Chi phí quảng cáo, không tính Google, tháng 10/2026", id="chip_then_period"),
        pytest.param("Chi phí quảng cáo tru Google ra\nKhông tính Google\nChỉ lấy Google\ntháng 10/2026",
                     "Chi phí quảng cáo, chỉ lấy Google, tháng 10/2026", id="newer_chip_wins"),
        pytest.param("Chi phí quảng cáo tháng 10/2026 tru Google, Facebook ra?\nTất cả kênh",
                     "Chi phí quảng cáo tháng 10/2026", id="all_channels_adds_no_clause"),
        pytest.param("du tru chi phí Google tháng 10/2026\nChỉ lấy Google",
                     "du tru chi phí Google tháng 10/2026, chỉ lấy Google", id="du_tru_kept"),
        pytest.param("Chi phí quảng cáo dạo này\ntháng 10/2026", "Chi phí quảng cáo dạo này\ntháng 10/2026",
                     id="no_chip_unchanged"),
        pytest.param("Chi phí quảng cáo tháng 10/2026 tru Google ra", "Chi phí quảng cáo tháng 10/2026 không tính Google",
                     id="no_clarification_ascii_tru_as_exclusion"),
    ],
)
def test_llm_question_folds_channel_chip_into_one_line(question, expected):
    """Kiểm tra câu gửi LLM (#127): có chip → 1 dòng, bỏ "tru <kênh> ra", chip thành mệnh đề; không chip → y hệt."""
    assert _llm_question(question) == expected
