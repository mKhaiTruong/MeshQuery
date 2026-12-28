"""Planner: kỳ không tròn grain, kỳ ngoài vùng dữ liệu, _spell_out_periods."""

import logging
from datetime import date

import pytest

from src.agents.planner import (
    _PARTIAL_MONTH,
    PlannerTicket,
    _expand_short_years,
    _spell_out_periods,
    analyze_ticket,
    resolve_periods,
)
from src.agents.query_registry import DataCoverage, Domain
from tests.test_agents.planner.support import (
    PARTIAL_MONTH_ASK_BACK,
    PROPOSAL_OUTPUT,
    PROPOSAL_QUESTION,
    VERIFIER_MATCH,
    metric_output,
    provider,
)

# ----- Kỳ không tròn grain: hỏi lại thay vì gắn nhãn cả tháng -----


def query_metric_provider(metric, domains, period_start, period_end):
    """Trả LLM giả: classifier chọn query_metric với kỳ cho sẵn; verifier đồng ý metric."""
    quotes = {"ad_spend": "chi phí quảng cáo", "attributed_revenue": "doanh thu quy gán"}
    return provider(
        {"status": "ready", "intent": "query_metric", "domains": domains, "metrics": [metric],
         "filters": {"period_start": period_start, "period_end": period_end}},
        {"verdict": "match", "metric": metric, "quote": quotes[metric]},
    )


@pytest.mark.parametrize(
    ("question", "metric", "domains", "period"),
    [
        pytest.param("Doanh thu quy gán từ 01/10/2026 đến 15/10/2026", "attributed_revenue", ["marketing"],
                     ("2026-10-01", "2026-10-16"), id="khoang_ngay"),
        pytest.param("Tổng chi phí quảng cáo ngày 15/10/2026", "ad_spend", ["marketing"],
                     ("2026-10-15", "2026-10-16"), id="mot_ngay"),
        pytest.param("Chi phí quảng cáo nửa đầu tháng 10/2026", "ad_spend", ["marketing"],
                     ("2026-10-01", "2026-11-01"), id="nua_dau_thang"),
        pytest.param("Chi phí quảng cáo cuối tháng 10/2026", "ad_spend", ["marketing"],
                     ("2026-10-01", "2026-11-01"), id="cuoi_thang"),
        pytest.param("Chi phí quảng cáo 7 ngày đầu tháng 10/2026", "ad_spend", ["marketing"],
                     ("2026-10-01", "2026-11-01"), id="n_ngay_dau"),
        pytest.param("Chi phí quảng cáo tuần cuối tháng 10/2026", "ad_spend", ["marketing"],
                     ("2026-10-01", "2026-11-01"), id="tuan_cuoi_thang"),
        # Nhiều tháng nhưng đầu / cuối lẻ: không được cộng dồn thành "08–10/2026".
        pytest.param("Tổng chi phí quảng cáo từ 15/08/2026 đến 31/10/2026", "ad_spend", ["marketing"],
                     ("2026-08-15", "2026-11-01"), id="nhieu_thang_dau_le"),
        pytest.param("Tổng chi phí quảng cáo từ 01/08/2026 đến 15/10/2026", "ad_spend", ["marketing"],
                     ("2026-08-01", "2026-10-16"), id="nhieu_thang_cuoi_le"),
    ],
)
async def test_partial_month_period_asks_back(question, metric, domains, period):
    """Kiểm tra kỳ chỉ là một phần tháng (khoảng ngày, một ngày, "nửa đầu / cuối tháng") thì hỏi lại.

    Trước đây các câu này ra ready: SQL bind đúng ngày nhưng báo cáo gắn nhãn "2026-10" như cả tháng,
    còn "nửa đầu tháng" bị resolve thành cả tháng 10 nên số sai.
    """
    run = await analyze_ticket(PlannerTicket(question=question), llm=query_metric_provider(metric, domains, *period))

    assert run.analysis.status == "needs_clarification"
    assert PARTIAL_MONTH_ASK_BACK in run.analysis.suggestions


J21_QUESTION = "xin roas bc cua tt trong 10 ngay cuoi t9/26"


@pytest.mark.parametrize(
    "question",
    [J21_QUESTION, "7 ngày đầu tháng 10/2026", "tuần đầu tháng 10/2026", "3 ngay dau thang 10"],
)
def test_partial_month_pattern_catches_n_days_and_weeks(question):
    """Kiểm tra regex kỳ lẻ bắt "<số> ngày đầu / cuối" (có / không dấu) và "tuần đầu / cuối tháng".

    J21 (held-out 6) "10 ngay cuoi t9/26" từng ra ready cả tháng 9 (số sai) vì regex không bắt cụm này.
    """
    assert _PARTIAL_MONTH.search(question)


@pytest.mark.parametrize("question", ["Chi phí quảng cáo tháng 10/2026", "10 ngày tới", "ngày đầu tiên"])
def test_partial_month_pattern_ignores_full_month(question):
    """Kiểm tra đối chứng: cả tháng, "10 ngày tới" (không có đầu / cuối) hay "ngày đầu tiên" (không có số) không khớp."""
    assert not _PARTIAL_MONTH.search(question)


async def test_j21_last_n_days_is_not_ready():
    """Kiểm tra lớp kỳ lẻ của J21: LLM trả ready cả tháng 9 thì check kỳ lẻ vẫn hỏi lại, không ra ready.

    Câu có dấu, bỏ "cua tt": guard "tt" mơ hồ chạy trước và return sớm, còn resolver nhánh này
    chưa đọc được "t9/26" (ra "Cung cấp kỳ chính"), cả hai đều che mất check kỳ lẻ.
    Dạng J21 gốc không dấu / viết tắt do test regex ``J21_QUESTION`` kiểm; luồng trọn "t9/26"
    sẽ thêm ở PR period-sum (resolver đọc được "T9/26").
    """
    client = provider(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["reported_roas"],
         "filters": {"period_start": "2026-09-01", "period_end": "2026-10-01"}},
        {"verdict": "match", "metric": "reported_roas", "quote": "roas bc"},
    )

    run = await analyze_ticket(PlannerTicket(question="xin roas bc trong 10 ngày cuối tháng 9/2026"), llm=client)

    assert run.analysis.status == "needs_clarification"
    assert PARTIAL_MONTH_ASK_BACK in run.analysis.suggestions


async def test_j21_short_form_end_to_end_asks_back_on_partial_month():
    """Kiểm tra luồng trọn J21 dạng không dấu / viết tắt: resolver đọc "t9/26" rồi check kỳ lẻ hỏi lại.

    Bỏ "cua tt" (guard "tt" return sớm, kênh không phải thứ J21 cần kiểm). Phải có đúng gợi ý của
    check kỳ lẻ, không phải "Cung cấp kỳ chính" (dấu hiệu resolver không đọc được "t9/26").
    """
    client = provider(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["reported_roas"],
         "filters": {"period_start": "2026-09-01", "period_end": "2026-10-01"}},
        {"verdict": "match", "metric": "reported_roas", "quote": "roas bc"},
    )

    run = await analyze_ticket(PlannerTicket(question="xin roas bc trong 10 ngay cuoi t9/26"), llm=client)

    assert run.analysis.status == "needs_clarification"
    assert PARTIAL_MONTH_ASK_BACK in run.analysis.suggestions, run.analysis.suggestions


def ad_spend_grain_provider(grain, period_start, period_end):
    """Trả LLM giả: query_metric chi phí quảng cáo với grain và kỳ cho sẵn; verifier đồng ý."""
    return provider(
        {"status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
         "filters": {"period_start": period_start, "period_end": period_end, "grain": grain}},
        {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"},
    )


async def test_partial_month_wording_asks_back_with_week_grain():
    """Kiểm tra "7 ngày đầu tháng 10" mà LLM trả grain week + cả tháng 10 thì vẫn hỏi lại.

    Trước đây _PARTIAL_MONTH chỉ xét grain month, còn kỳ 01/10→01/11 trải nhiều tuần nên lớp kỳ lẻ
    cũng bỏ qua → ready cả tháng 10 (số sai).
    """
    client = ad_spend_grain_provider("week", "2026-10-01", "2026-11-01")

    run = await analyze_ticket(PlannerTicket(question="Chi phí quảng cáo 7 ngày đầu tháng 10/2026"), llm=client)

    assert run.analysis.status == "needs_clarification"
    assert "App đang tính theo tuần — bạn muốn xem cả tuần chứa khoảng ngày này không?" in run.analysis.suggestions


@pytest.mark.parametrize(
    ("question", "grain", "period"),
    [
        pytest.param("Chi phí quảng cáo tháng 10/2026", "month", ("2026-10-01", "2026-11-01"), id="thang_tron"),
        pytest.param("Chi phí quảng cáo từ 05/10/2026 đến 11/10/2026", "week", ("2026-10-05", "2026-10-12"),
                     id="tuan_tron"),
    ],
)
async def test_whole_grain_period_stays_ready(question, grain, period):
    """Kiểm tra đối chứng: kỳ tròn tháng (grain month) / tròn tuần thứ Hai→thứ Hai (grain week) vẫn ready."""
    run = await analyze_ticket(PlannerTicket(question=question), llm=ad_spend_grain_provider(grain, *period))

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert run.analysis.filters.grain == grain


async def test_full_month_period_stays_ready():
    """Kiểm tra đối chứng: "Chi phí quảng cáo tháng 10/2026" (cả tháng, không từ "nửa / đầu / cuối") vẫn ready."""
    client = query_metric_provider("ad_spend", ["marketing"], "2026-10-01", "2026-11-01")

    run = await analyze_ticket(PlannerTicket(question="Chi phí quảng cáo tháng 10/2026"), llm=client)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert (run.analysis.filters.period_start, run.analysis.filters.period_end) == (date(2026, 10, 1), date(2026, 11, 1))


async def test_three_month_trend_stays_ready():
    """Kiểm tra đối chứng: trend 3 tháng (khoảng nhiều tháng, mỗi kỳ tròn tháng) không bị lớp kỳ lẻ chặn."""
    client = provider(
        {"status": "ready", "intent": "trend_analysis", "domains": ["marketing"], "metrics": ["ad_spend"],
         "filters": {"period_start": "2026-07-01", "period_end": "2026-10-01", "grain": "month"}},
    )

    run = await analyze_ticket(
        PlannerTicket(question="Chi phí quảng cáo theo chiến dịch từ tháng 7 đến tháng 9/2026"), llm=client
    )

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert len(run.analysis.trend_periods) == 3


# ----- Giới hạn #12: kỳ ngoài khoảng dữ liệu seed (08/2026 → 11/2026) → hỏi lại trước Gate 1 -----

COVERAGE_ASK_BACK = "Dữ liệu hiện có từ 08/2026 đến 11/2026 — chọn kỳ nằm trong khoảng này."


@pytest.mark.real_coverage
def test_catalog_coverage_is_aug_to_nov_2026_for_every_domain():
    """Kiểm tra catalog thật đọc ra 2026-08 → 2026-11 cho marketing lẫn sales (fixture nới rộng không che lỗi yaml)."""
    from src.agents.query_registry import _catalog_coverage, data_coverage

    _catalog_coverage.cache_clear()
    expected = DataCoverage(date(2026, 8, 1), date(2026, 11, 1))
    assert dict(data_coverage()) == {Domain.MARKETING: expected, Domain.SALES: expected}
    assert expected.end == date(2026, 12, 1)


@pytest.mark.real_coverage
@pytest.mark.parametrize(
    ("question", "output"),
    [
        pytest.param("Chi phí quảng cáo tháng 11/2030",
                     metric_output("query_metric", "ad_spend", ["marketing"],
                                    period_start="2030-11-01", period_end="2030-12-01"), id="11_2030"),
        pytest.param("Chi phí quảng cáo năm 2019",
                     metric_output("query_metric", "ad_spend", ["marketing"],
                                    period_start="2019-01-01", period_end="2020-01-01"), id="nam_2019"),
        # Q3/2026 = tháng 7–9: lệch một phần (tháng 7 chưa có dữ liệu) cũng hỏi lại, tránh tháng 7 đọc thành 0.
        pytest.param("Chi phí quảng cáo Q3/2026",
                     metric_output("query_metric", "ad_spend", ["marketing"],
                                    period_start="2026-07-01", period_end="2026-10-01"), id="Q3_lech_mot_phan"),
        # Kỳ chính trong coverage nhưng kỳ đối chiếu 7/2026 ngoài → vẫn hỏi lại.
        pytest.param("So sánh chi phí quảng cáo tháng 10/2026 với tháng 7/2026",
                     metric_output("compare_period", "ad_spend", ["marketing"],
                                    period_start="2026-10-01", period_end="2026-11-01",
                                    compare_start="2026-07-01", compare_end="2026-08-01"), id="compare_10_vs_7"),
    ],
)
async def test_period_outside_coverage_asks_back(caplog, question, output):
    """Kiểm tra kỳ (hoặc kỳ đối chiếu) có tháng ngoài 08–11/2026 → needs_clarification, không proposal, log warning.

    Log chỉ kèm kỳ + domain, không chép câu hỏi.
    """
    caplog.set_level(logging.WARNING, logger="ai20k.planner")
    client = provider(output, {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"})

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "needs_clarification"
    # Guard trước LLM bắt được (tháng 11/2030, năm 2019) thì kèm nút tháng. Q3 và câu so sánh đi qua LLM, mà nút ở đường đó
    # thuộc cờ code_decides, thư mục này ghim tắt (có cờ: tests/test_agents/test_ask_back_buttons.py).
    guarded = "2030" in question or "2019" in question
    months = ["Tháng 11/2026", "Tháng 10/2026", "Tháng 9/2026"] if guarded else []
    assert run.analysis.suggestions == [COVERAGE_ASK_BACK, *months]
    assert run.analysis.proposed is None
    records = [record for record in caplog.records if "period_outside_coverage" in record.getMessage()]
    assert len(records) == 1
    assert records[0].levelno == logging.WARNING
    assert "domains=marketing" in records[0].getMessage()
    assert question not in records[0].getMessage()


@pytest.mark.real_coverage
@pytest.mark.parametrize(
    ("question", "output", "window"),
    [
        pytest.param("Chi phí quảng cáo tháng 10/2026",
                     metric_output("query_metric", "ad_spend", ["marketing"],
                                    period_start="2026-10-01", period_end="2026-11-01"),
                     (date(2026, 10, 1), date(2026, 11, 1)), id="10_2026"),
        pytest.param("Tổng chi phí quảng cáo từ tháng 8 đến hết tháng 11 năm 2026 là bao nhiêu?",
                     metric_output("query_metric", "ad_spend", ["marketing"],
                                    period_start="2026-08-01", period_end="2026-12-01"),
                     (date(2026, 8, 1), date(2026, 12, 1)), id="08_den_11_2026"),
    ],
)
async def test_period_inside_coverage_stays_ready(question, output, window):
    """Đối chứng: kỳ nằm trọn trong 08–11/2026 (kể cả đúng hai đầu) → ready như cũ."""
    client = provider(output, {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"})

    run = await analyze_ticket(PlannerTicket(question=question), llm=client)

    assert run.analysis.status == "ready", run.analysis.suggestions
    assert (run.analysis.filters.period_start, run.analysis.filters.period_end) == window


@pytest.mark.real_coverage
async def test_proposal_candidate_outside_coverage_is_dropped():
    """Kiểm tra guard kênh chặn (như PROPOSAL_QUESTION) nhưng kỳ 11/2030 ngoài coverage → hỏi lại, không proposal."""
    output = {**PROPOSAL_OUTPUT, "filters": {**PROPOSAL_OUTPUT["filters"],
                                             "period_start": "2030-11-01", "period_end": "2030-12-01"}}
    question = PROPOSAL_QUESTION.replace("11/2026", "11/2030")

    run = await analyze_ticket(PlannerTicket(question=question), llm=provider(output, VERIFIER_MATCH))

    assert run.analysis.status == "needs_clarification"
    assert run.analysis.proposed is None


# ----- _spell_out_periods: viết lại các kiểu ghi kỳ parser bỏ sót thành dạng parser đọc được -----


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Chi phí quảng cáo tháng 9 và 10 năm 2026", "Chi phí quảng cáo tháng 9/2026 và tháng 10/2026"),
        ("Chi phí quảng cáo tháng 8, 9, 10 và 11 năm 2026",
         "Chi phí quảng cáo tháng 8/2026, tháng 9/2026, tháng 10/2026 và tháng 11/2026"),
        ("Chi phí quảng cáo T11.2026", "Chi phí quảng cáo tháng 11/2026"),
        ("Chi phí quảng cáo từ đầu quý IV/2026 đến hết tháng 11",
         "Chi phí quảng cáo từ tháng 10 đến hết tháng 11/2026"),
        ("Chi phí quảng cáo tháng 8 tới hết tháng 10/2026", "Chi phí quảng cáo từ tháng 8 đến hết tháng 10/2026"),
        # Đã đúng dạng parser đọc được / không nhắc kỳ → giữ nguyên.
        ("Chi phí quảng cáo tháng 11/2026", "Chi phí quảng cáo tháng 11/2026"),
        ("Chi phí quảng cáo từ tháng 8 đến hết tháng 10/2026", "Chi phí quảng cáo từ tháng 8 đến hết tháng 10/2026"),
        ("Chi phí quảng cáo theo kênh", "Chi phí quảng cáo theo kênh"),
    ],
)
def test_spell_out_periods(question, expected):
    """Kiểm tra 4 kiểu viết kỳ parser bỏ sót được viết lại thành dạng parser đọc; câu khác giữ nguyên."""
    assert _spell_out_periods(question) == expected


def test_spell_out_periods_keeps_quarter_ending_before_it_starts():
    """Kiểm tra "quý IV/2026 đến tháng 3": tháng cuối trước tháng đầu quý → không đoán, giữ nguyên câu."""
    question = "Chi phí quảng cáo từ đầu quý IV/2026 đến hết tháng 3"
    assert _spell_out_periods(question) == question


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("Chi phí quảng cáo tháng mười một năm 2026", "Chi phí quảng cáo tháng 11 năm 2026"),
        ("Chi phí quảng cáo tháng mười năm 2026", "Chi phí quảng cáo tháng 10 năm 2026"),
        ("Chi phí quảng cáo tháng năm năm 2026", "Chi phí quảng cáo tháng 5 năm 2026"),
        ("Chi phí quảng cáo tháng giêng năm 2026", "Chi phí quảng cáo tháng 1 năm 2026"),
        ("Chi phí quảng cáo Tháng Mười Hai năm 2026", "Chi phí quảng cáo tháng 12 năm 2026"),
        ("Chi phí quảng cáo tháng chạp năm 2026", "Chi phí quảng cáo tháng 12 năm 2026"),
        ("Chi phí quảng cáo tháng tư năm 2026", "Chi phí quảng cáo tháng 4 năm 2026"),
        # Chữ đổi xong mới chạy rule liệt kê tháng → "tháng chín và tháng mười năm 2026" vẫn tách đúng 2 tháng.
        ("Chi phí quảng cáo tháng chín và tháng mười năm 2026", "Chi phí quảng cáo tháng 9/2026 và tháng 10/2026"),
        # "tháng năm 2026" = "tháng, năm 2026": không có "năm <số năm>" ngay sau → không đổi thành tháng 5.
        ("Chi phí quảng cáo theo tháng năm 2026", "Chi phí quảng cáo theo tháng năm 2026"),
    ],
)
def test_spell_out_periods_month_words(question, expected):
    """Kiểm tra tên tháng viết bằng chữ đổi sang số, "mười một"/"mười hai" không bị cắt thành "mười"."""
    assert _spell_out_periods(question) == expected


@pytest.mark.parametrize(
    ("question", "start", "end"),
    [
        ("Chi phí quảng cáo tháng mười một năm 2026", date(2026, 11, 1), date(2026, 12, 1)),
        ("Chi phí quảng cáo tháng mười năm 2026", date(2026, 10, 1), date(2026, 11, 1)),
        ("Chi phí quảng cáo tháng năm năm 2026", date(2026, 5, 1), date(2026, 6, 1)),
        ("Chi phí quảng cáo tháng giêng năm 2026", date(2026, 1, 1), date(2026, 2, 1)),
    ],
)
def test_month_words_resolve_to_that_month_not_whole_year(question, start, end):
    """Kiểm tra lỗi gốc: "tháng mười một năm 2026" từng bị đọc thành cả năm 2026 → giờ ra đúng tháng."""
    target, base = resolve_periods(PlannerTicket(question=_expand_short_years(question)), False)
    assert (target, base) == ((start, end), None)


def test_month_word_list_resolves_to_both_months():
    """Kiểm tra lý do _MONTH_WORD không đòi năm phía sau: "tháng chín" (không năm riêng) vẫn được đổi số.

    Nếu chỉ đổi tháng có năm ngay sau, câu này chỉ còn tháng 10 → kỳ sai mà không báo.
    """
    question = _expand_short_years("Chi phí quảng cáo tháng chín và tháng mười năm 2026")
    assert resolve_periods(PlannerTicket(question=question), False) == ((date(2026, 9, 1), date(2026, 11, 1)), None)


def test_month_word_in_frequency_phrase_reads_no_period():
    """Kiểm tra cái giá chấp nhận: "mỗi tháng hai lần" bị đổi thành "tháng 2" nhưng không có năm → không ra kỳ, không lỗi."""
    question = _expand_short_years("Chi phí quảng cáo mỗi tháng hai lần")
    assert resolve_periods(PlannerTicket(question=question), False) == (None, None)
