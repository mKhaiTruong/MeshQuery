"""AR12 "Yellow": câu dễ nhưng code deterministic (alias / regex / guard) xử lý sai.

Câu trong file này viết TƯƠNG TỰ các mẫu AR12, không chép nguyên văn (AR12 là bộ đo, không phải dữ liệu tune).
LLM là fixture trả đúng nhãn → test chỉ đo phần code chạy sau LLM, không gọi provider.
"""

import json
from datetime import date
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents.planner import PlannerTicket, analyze_ticket
from src.agents.question_aliases import normalize_question


def provider(*outputs):
    return Mock(ainvoke=AsyncMock(side_effect=[AIMessage(content=json.dumps(value)) for value in outputs]))


def _ready(intent, metrics, domains, **filters):
    return {
        "status": "ready", "intent": intent, "domains": domains, "metrics": metrics,
        "filters": {"grain": "month", **filters}, "suggestions": [],
    }


async def _analyze(question, *outputs):
    return (await analyze_ticket(PlannerTicket(question=question), llm=provider(*outputs))).analysis


# ----- 1. Alias không dấu -----


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        # Từ nối kỳ + năm 2 số sau "tháng N/"
        pytest.param("dt qg gg thang 8/26", "doanh thu quy gán Google tháng 8/2026", id="thang_short_year"),
        pytest.param("so sanh chi phi quang cao thang 8 va thang 9/2026",
                     "so sánh chi phí quảng cáo tháng 8/2026 và tháng 9/2026", id="so_sanh_va"),
        pytest.param("roas bc tu thang 7 den thang 10/2026", "ROAS báo cáo từ tháng 7 đến tháng 10/2026",
                     id="tu_den_thang"),
        # "tN" trơn trước một tháng có năm
        pytest.param("cp qc t7 so voi t8/26", "chi phí quảng cáo tháng 7 so với tháng 8/2026", id="t_so_voi_t"),
        pytest.param("dt qg tu t7 den t9/2026", "doanh thu quy gán từ tháng 7 đến tháng 9/2026", id="tu_t_den_t"),
        pytest.param("xu huong cp ads t7-t10/26", "xu huong chi phí quảng cáo từ tháng 7 đến hết tháng 10/2026",
                     id="t_gach_t"),
        # Xếp hạng / toán tử / tiền
        pytest.param("xep hang 5 campaign roas bc thap nhat", "xếp hạng 5 campaign ROAS báo cáo thấp nhất",
                     id="xep_hang"),
        pytest.param("campaign co dt doi soat duoi 40 trieu", "campaign co doanh thu đối soát dưới 40 triệu", id="duoi_trieu"),
        pytest.param("roas thuc te lon hon 3", "ROAS đối soát lớn hơn 3", id="roas_thuc_te"),
        pytest.param("roas doi soat thuc te khong qua 1", "ROAS đối soát không quá 1", id="roas_doi_soat_thuc_te"),
        pytest.param("doanh thu nen tang bao cao cua Google", "doanh thu quy gán cua Google", id="dt_nen_tang"),
        # Loại kênh: "bo" / "tru kenh" trước kênh, "ngoai tru", "ko lay"
        pytest.param("chi phi thang 9/2026 bo Email", "chi phi tháng 9/2026 bỏ Email", id="bo_kenh"),
        pytest.param("chi phi thang 9/2026, tru kenh fb", "chi phi tháng 9/2026, trừ kênh Facebook", id="tru_kenh"),
        pytest.param("lay tat ca kenh ngoai tru Email", "lay tất cả kênh ngoại trừ Email", id="ngoai_tru"),
        pytest.param("ko lay TikTok", "không lấy TikTok", id="ko_lay"),
        # UC03: "nhung" trước chỉ số → "nhưng"; "nguong"; "chenh lech"
        pytest.param("roas bc cao nhung roas ds thap", "ROAS báo cáo cao nhưng ROAS đối soát thấp", id="nhung_uc03"),
        pytest.param("chenh lech roas, nguong 60%", "chênh lệch roas, ngưỡng 60%", id="nguong"),
    ],
)
def test_unaccented_aliases(question, expected):
    """Kiểm tra alias không dấu AR12 đổi đúng sang chữ có dấu mà regex Planner đọc được."""
    from src.agents.planner import _expand_short_years

    assert _expand_short_years(normalize_question(question)) == expected


@pytest.mark.parametrize(
    "question",
    [
        # J32: "tru" trơn trước kênh (không có "kênh") giữ nguyên → guard _ascii_tru vẫn hỏi lại kèm proposal.
        pytest.param("roas bc thang 11/2026 tru gg ra", id="J32_tru_tron"),
        pytest.param("chi phi bo phan Google", id="bo_phan"),
        pytest.param("nhung chien dich nao", id="nhung_la_nhung"),
        pytest.param("tháng 9/99", id="nam_ngoai_khoang"),
        pytest.param("T10 thế nào", id="t_tron_mot_minh"),
    ],
)
def test_unaccented_aliases_keep_ambiguous_words(question):
    """Kiểm tra từ đa nghĩa không có ngữ cảnh rõ được giữ nguyên."""
    kept = normalize_question(question)
    for word in ("tru", "toan bo", "bo phan", "nhung", "9/99", "T10"):
        if word in question:
            assert word in kept


async def test_j32_plain_tru_still_asks_back_with_proposal():
    """J32 giữ nguyên: "tru gg ra" không dấu → hỏi lại kênh kèm proposal (không ready thẳng)."""
    llm = _ready("query_metric", ["ad_spend"], ["marketing"], exclude_channels=["google"])
    verdict = {"verdict": "match", "metric": "ad_spend", "quote": "chi phi quang cao"}
    analysis = await _analyze("chi phi quang cao thang 10/2026 tru gg ra", llm, verdict)
    assert analysis.status == "needs_clarification"
    assert analysis.proposed is not None
    assert analysis.proposed.filters.exclude_channels == ["google"]


async def test_unaccented_rank_question_is_ready():
    """Kiểm tra "xep hang … cao nhat" không dấu → rank_metric đọc được chiều + số lượng."""
    analysis = await _analyze(
        "xep hang 7 chien dich co chi phi quang cao cao nhat thang 10/2026",
        _ready("rank_metric", ["ad_spend"], ["marketing"]),
    )
    assert analysis.status == "ready"
    assert (analysis.ranking.limit, analysis.ranking.direction) == (7, "desc")


async def test_unaccented_threshold_question_is_ready():
    """Kiểm tra "duoi 40 trieu" không dấu → filter_metric đọc được toán tử + đơn vị."""
    analysis = await _analyze(
        "campaign nao dt doi soat duoi 40 trieu thang 10/2026",
        _ready("filter_metric", ["reconciled_revenue"], ["sales"]),
    )
    assert analysis.status == "ready"
    assert analysis.threshold.operator == "lt"


async def test_unaccented_exclude_with_bo_is_ready():
    """Kiểm tra "bo Email" không dấu → mệnh đề loại kênh đọc được, không hỏi chip kênh."""
    analysis = await _analyze(
        "theo doi ROAS thuc te cua cac kenh tu t7 den t10/2026, bo Email",
        _ready("trend_analysis", ["reconciled_roas"], ["marketing", "sales"], exclude_channels=["email"]),
    )
    assert analysis.status == "ready"
    assert analysis.filters.exclude_channels == ["email"]
    assert (analysis.filters.period_start, analysis.filters.period_end) == (date(2026, 7, 1), date(2026, 11, 1))


async def test_unaccented_low_ratio_is_read():
    """Kiểm tra "nguong 50%" không dấu → low_ratio 0.5 cho UC03."""
    analysis = await _analyze(
        "kiem tra chenh lech roas bao cao va roas doi soat thang 9/2026, nguong 60%",
        _ready("UC03", ["reported_roas", "reconciled_roas"], ["marketing", "sales"]),
    )
    assert analysis.status == "ready"
    assert analysis.filters.low_ratio == 0.6


# ----- 2. Dùng chung năm + "giữa tháng A và tháng B" + so sánh kỳ của một kênh -----


def _compare(**filters):
    return _ready("compare_period", ["ad_spend"], ["marketing"], **filters)


@pytest.mark.parametrize(
    "question",
    [
        pytest.param("So sánh chi phí quảng cáo tháng 7 với tháng 8/2026", id="voi_dung_chung_nam"),
        pytest.param("chi phi quang cao t7 voi t8/26 thay doi the nao", id="t_voi_t_khong_dau"),
    ],
)
async def test_shared_year_with_voi(question):
    """Kiểm tra "tháng A với tháng B/YYYY": tháng A mượn năm của tháng B → ready, không hỏi lại năm."""
    analysis = await _analyze(question, _compare())
    assert analysis.status == "ready"
    assert (analysis.filters.compare_start, analysis.filters.period_start) == (date(2026, 7, 1), date(2026, 8, 1))


async def test_giua_two_months_is_comparison_not_half_month():
    """Kiểm tra "giữa tháng 7 và tháng 10/2026" = giữa hai kỳ → ready, không hỏi "cả tháng chứa khoảng ngày"."""
    analysis = await _analyze("Đối chiếu chi phí quảng cáo giữa tháng 7 và tháng 10/2026", _compare())
    assert analysis.status == "ready"
    assert (analysis.filters.compare_start, analysis.filters.period_start) == (date(2026, 7, 1), date(2026, 10, 1))


async def test_giua_thang_alone_still_asks_back():
    """Đối chứng: "giữa tháng 9/2026" đứng một mình vẫn là nửa tháng → hỏi lại như cũ."""
    analysis = await _analyze(
        "Chi phí quảng cáo giữa tháng 9/2026",
        _ready("query_metric", ["ad_spend"], ["marketing"]),
        {"verdict": "match", "metric": "ad_spend", "quote": "Chi phí quảng cáo"},
    )
    assert analysis.status == "needs_clarification"


async def test_single_channel_period_comparison_keeps_channel():
    """Kiểm tra so sánh KỲ của một kênh ("so sánh … Google tháng 9 và tháng 10") → ready, giữ channels=[google]."""
    analysis = await _analyze(
        "so sanh chi phi quang cao Google thang 9 va thang 10/2026", _compare(channels=["google"]),
    )
    assert analysis.status == "ready"
    assert analysis.filters.channels == ["google"]


@pytest.mark.parametrize(
    "question",
    [
        pytest.param("So sánh chi phí quảng cáo Google và Facebook tháng 9 và tháng 10/2026", id="hai_kenh"),
        pytest.param("So sánh chi phí quảng cáo Google với tổng tháng 9 và tháng 10/2026", id="kenh_voi_tong"),
    ],
)
async def test_channel_comparison_still_asks_back(question):
    """Đối chứng: so sánh giữa các kênh / kênh với tổng → không tin channels của LLM, hỏi lại như cũ."""
    analysis = await _analyze(question, _compare(channels=["google"]))
    assert analysis.status == "needs_clarification"


# ----- 3. Kênh không có dữ liệu: sàn TMĐT -----


@pytest.mark.parametrize(
    ("question", "name"),
    [
        pytest.param("doanh thu cua Tiki thang 9 tang bao nhieu", "Tiki", id="tiki"),
        pytest.param("Chi phí quảng cáo Sendo tháng 10/2026", "Sendo", id="sendo"),
        pytest.param("doanh thu lazada thang 11/2026", "lazada", id="lazada"),
    ],
)
async def test_marketplace_channels_are_unsupported(question, name):
    """Kiểm tra Lazada / Tiki / Sendo → unsupported với message kênh chưa có dữ liệu (kể cả khi LLM hỏi lại)."""
    asks = {"status": "needs_clarification", "suggestions": ["Cung cấp kỳ chính, kèm năm."]}
    analysis = await _analyze(question, asks)
    assert analysis.status == "unsupported"
    assert f"Chưa có dữ liệu kênh {name}." in analysis.unsupported_message


async def test_tiktok_is_not_read_as_tiki():
    """Đối chứng: "TikTok" không bị nhận nhầm là "Tiki"."""
    from src.agents.planner import unavailable_channels

    assert unavailable_channels("Chi phí TikTok tháng 10/2026") == []


# ----- 4. Sales-only + lọc kênh → báo chưa hỗ trợ sớm, không hỏi chip kênh / ngưỡng -----

_ASK = {"status": "needs_clarification", "suggestions": ["Xác nhận danh sách kênh cần lấy và kênh cần loại trừ."]}


@pytest.mark.parametrize(
    "question",
    [
        pytest.param("doanh thu doi soat thang 10/2026, lay het tru kenh Email", id="tru_kenh"),
        pytest.param("dt doi soat gg t9 voi t10/26 the nao", id="so_sanh_mot_kenh"),
        pytest.param("Chiến dịch nào có doanh thu đối soát trên 40 triệu tháng 10/2026, không tính Facebook?",
                     id="nguong_khong_tinh"),
    ],
)
async def test_sales_only_with_channel_is_refused_early_when_llm_asks(question):
    """Kiểm tra LLM hỏi lại câu doanh thu đối soát + kênh → unsupported với message rõ, không chip."""
    from src.agents.planner import SALES_CHANNEL_FILTER_MESSAGE

    analysis = await _analyze(question, _ASK)
    assert analysis.status == "unsupported"
    assert analysis.unsupported_message == SALES_CHANNEL_FILTER_MESSAGE


async def test_sales_only_with_channel_is_refused_instead_of_threshold_chip():
    """Kiểm tra LLM READY filter_metric Sales + loại kênh nhưng thiếu ngưỡng rõ → unsupported thay vì chip ngưỡng."""
    analysis = await _analyze(
        "Chiến dịch nào có doanh thu đối soát cao tháng 10/2026, không tính Facebook?",
        _ready("filter_metric", ["reconciled_revenue"], ["sales"], exclude_channels=["facebook"]),
    )
    assert analysis.status == "unsupported"


async def test_reconciled_roas_with_channel_is_not_refused():
    """Đối chứng: ROAS đối soát (Marketing + Sales) lọc kênh ở Marketing vẫn hợp lệ → ready."""
    verdict = {"verdict": "match", "metric": "reconciled_roas", "quote": "ROAS đối soát"}
    analysis = await _analyze(
        "ROAS đối soát tháng 10/2026, không tính Email",
        _ready("query_metric", ["reconciled_roas"], ["marketing", "sales"], exclude_channels=["email"]), verdict,
    )
    assert analysis.status == "ready"
    assert analysis.filters.exclude_channels == ["email"]


async def test_sales_only_without_channel_is_untouched():
    """Đối chứng: doanh thu đối soát không nhắc kênh → LLM hỏi lại thì vẫn hỏi lại như cũ."""
    analysis = await _analyze("Doanh thu đối soát thế nào?", {
        "status": "needs_clarification", "suggestions": ["Cung cấp kỳ chính, kèm năm."],
    })
    assert analysis.status == "needs_clarification"


# ----- 5. UC03 kèm ngưỡng ROAS tuyệt đối → hỏi lại, không lờ điều kiện -----

_UC03 = _ready("UC03", ["reported_roas", "reconciled_roas"], ["marketing", "sales"])
_GAP_Q = "Liệt kê chiến dịch có ROAS báo cáo trên 6 nhưng ROAS đối soát dưới 1.2 trong tháng 9/2026."


@pytest.mark.parametrize(
    ("question", "chip"),
    [
        pytest.param(_GAP_Q, "Lọc ROAS đối soát < 1.2", id="tren_duoi"),
        pytest.param("campaign co roas bao cao > 4 va roas thuc te < 0.7 thang 10/2026", "Lọc ROAS đối soát < 0.7",
                     id="ky_hieu_khong_dau"),
        pytest.param("Campaign Facebook nào báo ROAS tốt nhưng đối soát lại thấp hơn 2 trong tháng 9/2026?",
                     "Lọc ROAS đối soát < 2", id="doi_lap_khong_nhan"),
    ],
)
async def test_roas_gap_with_absolute_threshold_asks_back_without_llm(question, chip):
    """Kiểm tra UC03 + số ROAS tuyệt đối → hỏi lại với 2 chip, KHÔNG gọi LLM (tránh 502 / lờ điều kiện)."""
    from src.agents.planner import ROAS_GAP_STANDARD_CHIP

    llm = provider()  # gọi LLM sẽ StopAsyncIteration
    run = await analyze_ticket(PlannerTicket(question=question), llm=llm)
    assert run.analysis.status == "needs_clarification"
    assert run.analysis.suggestions == [ROAS_GAP_STANDARD_CHIP, chip]
    llm.ainvoke.assert_not_called()


@pytest.mark.parametrize(
    "question",
    [
        pytest.param("Chiến dịch nào ROAS báo cáo cao nhưng ROAS đối soát thấp tháng 9/2026, ngưỡng 60%", id="nguong_pt"),
        pytest.param("Campaign ROAS báo cáo cao nhưng ROAS đối soát thấp tháng 9/2026, chi phí trên 10 triệu",
                     id="so_tien"),
    ],
)
async def test_roas_gap_with_relative_threshold_runs_as_before(question):
    """Đối chứng: "ngưỡng 60%" (low_ratio) / số tiền không phải ngưỡng ROAS tuyệt đối → UC03 như cũ."""
    analysis = await _analyze(question, _UC03)
    assert (analysis.status, analysis.intent) == ("ready", "UC03")


async def test_standard_chip_leads_to_uc03():
    """Kiểm tra bấm chip chuẩn ROAS gap → không hỏi lại nữa, ra UC03."""
    from src.agents.planner import ROAS_GAP_STANDARD_CHIP

    analysis = await _analyze(f"{_GAP_Q}\n{ROAS_GAP_STANDARD_CHIP}", _UC03)
    assert (analysis.status, analysis.intent) == ("ready", "UC03")


async def test_filter_chip_leads_to_one_threshold():
    """Kiểm tra bấm chip "Lọc ROAS đối soát < 1.2" → filter_metric đọc ngưỡng từ dòng chip (câu gốc có 2 số)."""
    analysis = await _analyze(
        f"{_GAP_Q}\nLọc ROAS đối soát < 1.2", _ready("filter_metric", ["reconciled_roas"], ["marketing", "sales"]),
    )
    assert analysis.status == "ready"
    assert (analysis.threshold.operator, str(analysis.threshold.value)) == ("lt", "1.2")


# ----- 7. Xếp hạng thiếu metric → hỏi metric, không unsupported -----

_UNSUPPORTED = {"status": "unsupported", "intent": None, "domains": [], "metrics": [], "filters": None,
                "suggestions": []}
_RANK_CHIPS = [
    "Dùng chi phí quảng cáo.", "Dùng doanh thu quy gán quảng cáo.", "Dùng doanh thu đối soát.",
    "Dùng ROAS báo cáo.", "Dùng ROAS đối soát.",
]


@pytest.mark.parametrize(
    "question",
    [
        pytest.param("Top 3 chiến dịch tháng 10/2026.", id="top_n"),
        pytest.param("xep hang 10 campaign Google thang 9/2026", id="xep_hang_kenh_khong_dau"),
    ],
)
async def test_rank_without_metric_asks_metric(question):
    """Kiểm tra "Top N chiến dịch" + kỳ, không nêu chỉ số, LLM unsupported → hỏi chỉ số bằng chip."""
    analysis = await _analyze(question, _UNSUPPORTED)
    assert analysis.status == "needs_clarification"
    assert analysis.suggestions == _RANK_CHIPS


async def test_rank_metric_chip_leads_to_ready_ranking():
    """Kiểm tra bấm chip chỉ số → rank_metric ready, "top" = giảm dần."""
    analysis = await _analyze(
        "Top 3 chiến dịch tháng 10/2026.\nDùng chi phí quảng cáo.", _ready("rank_metric", ["ad_spend"], ["marketing"]),
    )
    assert analysis.status == "ready"
    assert (analysis.ranking.limit, analysis.ranking.direction) == (3, "desc")


@pytest.mark.parametrize(
    "question",
    [
        pytest.param("Top 5 sản phẩm bán chạy tháng 10/2026", id="khong_phai_chien_dich"),
        pytest.param("Top 5 chiến dịch nhiều lượt click nhất tháng 10/2026", id="chi_so_ngoai_catalog"),
    ],
)
async def test_rank_out_of_scope_stays_unsupported(question):
    """Đối chứng: còn danh từ / chỉ số khác ngoài catalog → giữ unsupported của LLM."""
    analysis = await _analyze(question, _UNSUPPORTED)
    assert analysis.status == "unsupported"


# ----- 8. "Tiêu nhiều ngân sách nhất" = chi phí quảng cáo (đã chi) -----


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        pytest.param("4 chiến dịch tiêu nhiều ngân sách nhất", "4 chiến dịch chi phí quảng cáo cao nhất", id="nhieu"),
        pytest.param("3 campaign chi it tien nhat", "3 campaign chi phí quảng cáo thấp nhất", id="it_khong_dau"),
        pytest.param("chiến dịch tiêu tốn ngân sách", "chiến dịch chi phí quảng cáo", id="khong_nhat"),
        pytest.param("ngân sách dự kiến tháng 12", "ngân sách dự kiến tháng 12", id="du_kien_giu"),
        pytest.param("tiêu ngân sách kế hoạch", "tiêu ngân sách kế hoạch", id="ke_hoach_giu"),
        pytest.param("chi phí quảng cáo", "chi phí quảng cáo", id="chi_phi_khong_doi"),
    ],
)
def test_spent_budget_alias(question, expected):
    """Kiểm tra "tiêu/chi … ngân sách/tiền" (đã chi) → chi phí quảng cáo; ngân sách dự kiến / kế hoạch giữ nguyên."""
    assert normalize_question(question) == expected


async def test_spent_budget_rank_is_ready():
    """Kiểm tra "4 chiến dịch tiêu nhiều ngân sách nhất … chỉ xét Facebook và Google" → rank ad_spend desc 4."""
    analysis = await _analyze(
        "Cần 4 chiến dịch tiêu nhiều ngân sách nhất tháng 9/2026, chỉ xét Facebook và Google.",
        _ready("rank_metric", ["ad_spend"], ["marketing"], channels=["facebook", "google"]),
    )
    assert analysis.status == "ready"
    assert (analysis.ranking.limit, analysis.ranking.direction) == (4, "desc")
    assert analysis.filters.channels == ["facebook", "google"]


# ----- 9. LLM trả unsupported cho câu chỉ có metric + kỳ ngoài coverage → hỏi lại kỳ -----

_UNSUPPORTED = {"status": "unsupported", "intent": None, "domains": [], "metrics": [], "filters": None, "suggestions": []}


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        pytest.param("chi phi ads thang 9/2026", "chi phí quảng cáo tháng 9/2026", id="khong_dau"),
        pytest.param("Chi phí ads quý 4/2026", "chi phí quảng cáo quý 4/2026", id="co_dau"),
    ],
)
def test_chi_phi_ads_alias(question, expected):
    """Kiểm tra "chi phi ads" / "chi phí ads" → chi phí quảng cáo (trước đây không được chuẩn hóa)."""
    assert normalize_question(question).casefold() == expected


@pytest.mark.real_coverage
@pytest.mark.parametrize(
    "question",
    [
        pytest.param("cp ads quy 3/2026, ko tinh gg va tru tiktok", id="kenh_khong_dau"),
        pytest.param("Chi phí ads tháng 7/2026 không tính Email nhé", id="thang_7"),
        pytest.param("roas doi soat quy 3/2026", id="hai_domain"),
    ],
)
async def test_unsupported_outside_coverage_asks_period(question):
    """Kiểm tra LLM trả unsupported cho câu chỉ metric + kỳ ngoài coverage (08–11/2026) → hỏi lại kỳ hợp lệ."""
    analysis = await _analyze(question, _UNSUPPORTED)
    assert analysis.status == "needs_clarification"
    assert analysis.suggestions == [
        "Dữ liệu hiện có từ 08/2026 đến 11/2026 — chọn kỳ nằm trong khoảng này.", "Tháng 11/2026", "Tháng 10/2026", "Tháng 9/2026",
    ]


@pytest.mark.real_coverage
@pytest.mark.parametrize(
    "question",
    [
        pytest.param("Dự báo chi phí ads quý 3/2026", id="du_bao"),
        pytest.param("du doan chi phi ads thang 12/2026", id="du_doan"),
        pytest.param("Lấy chi phí ads tháng 6/2026 rồi cập nhật vào hệ thống", id="ghi"),
        pytest.param("xoa chi phi ads quy 3/2026", id="xoa"),
        pytest.param("SELECT chi phí quảng cáo tháng 7/2026 FROM ads", id="sql"),
        pytest.param("chi phí ads quý 3/2026 của Zalo", id="kenh_chua_co"),
        pytest.param("doanh thu đối soát quý 3/2026 không tính TikTok", id="sales_loc_kenh"),
        pytest.param("chi phí ads quý 3/2026 của từng nhân viên", id="chu_de_la"),
        pytest.param("lợi nhuận tháng 7/2026", id="khong_metric"),
    ],
)
async def test_unsupported_with_other_reason_stays_unsupported(question):
    """Kiểm tra câu có lý do ngoài phạm vi khác (dự báo, ghi, SQL, kênh chưa có, Sales lọc kênh…) vẫn unsupported."""
    analysis = await _analyze(question, _UNSUPPORTED)
    assert analysis.status == "unsupported"


@pytest.mark.real_coverage
async def test_unsupported_inside_coverage_stays_unsupported():
    """Kiểm tra kỳ nằm trong coverage → không có gì để hỏi lại, giữ unsupported của LLM."""
    analysis = await _analyze("chi phi ads thang 10/2026", _UNSUPPORTED)
    assert analysis.status == "unsupported"
