"""Kỳ viết "3/2026" không có chữ tháng / tuần / quý (issue #1, #3): đi theo loại câu đã nêu, không có thì hỏi bằng nút."""

import pytest

from src.agents.bare_periods import bare_period_chips, spell_bare_periods
from src.agents.planner import PlannerTicket, _expand_short_years, analyze_ticket
from src.agents.planner_periods import ticket_periods
from src.agents.question_aliases import normalize_question
from src.models.schemas import ClarificationAnswer, PlannerStatus, TicketCreate
from tests.test_services.ticket_support import MGR, FakePlanner, _service, ready


def read(question):
    text = _expand_short_years(normalize_question(question))
    windows, partial, *_ = ticket_periods(PlannerTicket(question=text), False)
    return [(start.isoformat(), end.isoformat()) for start, end in windows], partial


@pytest.mark.parametrize(("bare", "spelled"), [
    # Tháng (issue #1)
    ("chi phí tháng 9/2026 vs 10/2026", "chi phí tháng 9/2026 vs tháng 10/2026"),
    ("chi phí tháng 9 với 10/2026", "chi phí tháng 9 với tháng 10/2026"),
    ("chi phí tháng 8, 9 và 10/2026", "chi phí tháng 8, tháng 9 và tháng 10/2026"),
    ("chi phí từ t8 đến 10/2026", "chi phí từ tháng 8 đến tháng 10/2026"),
    ("chi phí tháng 8-10/2026", "chi phí tháng 8 đến tháng 10/2026"),
    ("doanh thu đối soát từ giữa tháng 9 tới hết 10/2026", "doanh thu đối soát từ giữa tháng 9 tới hết tháng 10/2026"),
    ("tình hình tháng này đi (10/2026)", "tình hình tháng này đi (tháng 10/2026)"),
    ("chi phí quảng cáo tháng 10 top 5\n10/2026", "chi phí quảng cáo tháng 10 top 5\ntháng 10/2026"),
    # Tuần
    ("chi phí tuần 36/2026 và 37/2026", "chi phí tuần 36/2026 và tuần 37/2026"),
    ("chi phí 10/2026 so với tuần 9/2026", "chi phí tuần 10/2026 so với tuần 9/2026"),
    ("chi phí tuần 36 và 37/2026", "chi phí tuần 36/2026 và tuần 37/2026"),
    ("chi phí tuần 36, 37 và 38/2026", "chi phí tuần 36/2026 và tuần 37/2026 và tuần 38/2026"),
    ("chi phí tuần 36-37/2026", "chi phí tuần 36/2026 và tuần 37/2026"),
    ("chi phi tuan 36/2026 va 37/2026", "chi phí tuần 36/2026 và tuần 37/2026"),
    ("chi phí w36 và w37/2026", "chi phí tuần 36/2026 và tuần 37/2026"),
    # Quý
    ("chi phí quý 2/2026 và 3/2026", "chi phí quý 2/2026 và quý 3/2026"),
    ("chi phí q3 và q4/2026", "chi phí quý 3/2026 và quý 4/2026"),  # trước đây chỉ đọc quý 4
    ("chi phí Q3 và 4/2026", "chi phí quý 3/2026 và quý 4/2026"),
    ("chi phí quý III và IV/2026", "chi phí quý 3/2026 và quý 4/2026"),
    ("chi phí quí 3/2026", "chi phí quý 3/2026"),  # trước đây đọc thành tháng 3
])
def test_follows_the_unit_the_question_names(bare, spelled):
    assert read(bare) == read(spelled)
    assert read(bare)[0]
    assert bare_period_chips(bare) == []


@pytest.mark.parametrize(("question", "chips"), [
    ("chi phí 3/2026", ["Tháng 3/2026", "Tuần 3/2026", "Quý 3/2026"]),
    ("CHI PHÍ 03 / 2026", ["Tháng 3/2026", "Tuần 3/2026", "Quý 3/2026"]),
    ("chi phí 10/2026", ["Tháng 10/2026", "Tuần 10/2026"]),  # không có quý 10
    ("chi phí 37/2026", ["Tuần 37/2026"]),
    ("so sánh chi phí 9/2026 và 10/2026", ["Tháng 9/2026 và tháng 10/2026", "Tuần 9/2026 và tuần 10/2026"]),
    ("chi phí từ 8 đến 10/2026", ["Tháng 8 đến tháng 10/2026", "Tuần 8/2026 đến tuần 10/2026"]),
    ("chi phí 8/2026-10/2026", ["Tháng 8 đến tháng 10/2026", "Tuần 8/2026 đến tuần 10/2026"]),
    ("top 5, 10/2026", ["Tháng 10/2026", "Tuần 10/2026"]),  # "5" là số đếm
    # Loại đã nêu không hợp với số, hoặc câu nêu 2 loại
    ("chi phí quý 2/2026 và 10/2026", ["Tháng 10/2026", "Tuần 10/2026"]),
    ("chi phí tháng 9/2026, tuần 36/2026 và 10/2026", ["Tháng 10/2026", "Tuần 10/2026"]),
    # Cách chia và độ dài không nói 10/2026 là gì
    ("chi phí từng tuần trong 10/2026", ["Tháng 10/2026", "Tuần 10/2026"]),
    ("chi phí 3 tháng tính đến 10/2026", ["Tháng 10/2026", "Tuần 10/2026"]),
    ("top 5 chiến dịch chi phí cao nhất\n10/2026", ["Tháng 10/2026", "Tuần 10/2026"]),
])
def test_asks_when_the_unit_is_not_named(question, chips):
    assert bare_period_chips(question) == chips
    assert bare_period_chips(normalize_question(question)) == chips


@pytest.mark.parametrize("question", [
    "doanh thu quy gán 3/2026", "doanh thu quy gan 3/2026", "dt qg 3/2026", "DOANH THU QUY GAN 3/2026", "doanh thu quý gán 3/2026",
    "quy mô chi phí 3/2026", "quy đổi ra triệu 3/2026", "quý công ty cho xin chi phí 3/2026",
])
def test_quy_gan_is_not_a_quarter(question):
    """Khuê 2026-12-25: phân biệt "quy" (quý không dấu) với "quy gán"."""
    assert bare_period_chips(question) == bare_period_chips(normalize_question(question)) == ["Tháng 3/2026", "Tuần 3/2026", "Quý 3/2026"]


def test_quy_gan_next_to_a_real_quarter():
    assert read("doanh thu quy gan quy 3/2026 va 4/2026") == read("doanh thu quy gán quý 3/2026 và quý 4/2026")
    assert read("dt qg thang 9/2026 va 10/2026") == read("doanh thu quy gán tháng 9/2026 và tháng 10/2026")
    assert spell_bare_periods("chi phi quy nay so voi 3/2026") == "chi phi quy nay so voi quý 3/2026"


@pytest.mark.parametrize("question", [
    # Thiếu năm ở đầu sau, hoặc có "ngày" / chữ gõ sai: không chắc → luồng cũ hỏi lại.
    "chi phí từ 8/2026 đến 10", "chi phí ngày 5 10/2026", "chi phí ngày 5/2026", "thangs 9/2026",
    # Không phải kỳ, hoặc đã đọc được.
    "chi phí 60/2026", "tỉ lệ 1/2000", "chi phí 31/10/2026", "từ 01/08/2026 đến 31/10/2026", "chi phí 10/26", "sale 12/12",
    "chi phí 2026-10", "chi phí tháng 10/2026", "chi phi thang 10/2026", "chi phí t10/2026", "chi phí tuần 36/2026", "chi phí Q3/2026",
])
def test_leaves_the_rest_alone(question):
    assert spell_bare_periods(question) == question
    assert bare_period_chips(question) == []


@pytest.mark.parametrize(("question", "answer", "expected"), [
    ("chi phí 3/2026", "Tháng 3/2026", "chi phí tháng 3/2026"),
    ("chi phí 3/2026", "Tuần 3/2026", "chi phí tuần 3/2026"),
    ("chi phí 3/2026", "Quý 3/2026", "chi phí quý 3/2026"),
    ("chi phí 3/2026", "tuần nhé", "chi phí tuần 3/2026"),
    ("chi phí 3/2026", "theo quy", "chi phí quý 3/2026"),
    ("chi phí 9/2026", "tháng 10/2026", "chi phí tháng 10/2026"),  # đổi hẳn sang kỳ khác
    ("so sánh 9/2026 và 10/2026", "Tuần 9/2026 và tuần 10/2026", "so sánh tuần 9/2026 và tuần 10/2026"),
    ("chi phí từ 8 đến 10/2026", "Tháng 8 đến tháng 10/2026", "chi phí từ tháng 8 đến tháng 10/2026"),
    ("chi phí 9 vs 10/2026", "Tháng 9/2026 và tháng 10/2026", "chi phí tháng 9/2026 vs tháng 10/2026"),
    ("top 5 chiến dịch\n10/2026", "Tháng 10/2026", "top 5 chiến dịch\ntháng 10/2026"),
    # Trả lời kèm việc khác, hoặc trả lời câu hỏi khác → giữ nguyên dòng đó
    ("chi phí 10/2026", "tháng 10/2026, bỏ Google", "chi phí tháng 10/2026\ntháng 10/2026, bỏ Google"),
    ("doanh thu 3/2026", "Dùng doanh thu quy gán.", "doanh thu 3/2026\nDùng doanh thu quy gán."),
    ("doanh thu 3/2026", "Dung doanh thu quy gan", "doanh thu 3/2026\nDung doanh thu quy gan"),
])
def test_the_chosen_unit_is_written_into_the_question(question, answer, expected):
    assert spell_bare_periods(f"{question}\n{answer}") == expected


def test_every_chip_settles_the_question():
    for question in ("chi phí 3/2026", "chi phí 9/2026 và 10/2026", "chi phí từ 8 đến 10/2026", "chi phí 8, 9 và 10/2026", "chi phí quý 2/2026 và 10/2026"):
        for chip in bare_period_chips(question):
            text = spell_bare_periods(f"{question}\n{chip}")
            assert "\n" not in text and bare_period_chips(text) == []
            assert spell_bare_periods(text) == text
            assert read(text)[0] and not read(text)[1]


async def test_planner_asks_before_any_llm_call_and_refuses_first():
    run = await analyze_ticket(PlannerTicket(question="chi phí quảng cáo 3/2026"))  # không có LLM: gọi là lỗi
    assert run.analysis.status == PlannerStatus.NEEDS_CLARIFICATION
    assert run.analysis.suggestions == ["Tháng 3/2026", "Tuần 3/2026", "Quý 3/2026"]
    refused = await analyze_ticket(PlannerTicket(question="dự báo chi phí quảng cáo 12/2026"))
    assert refused.analysis.status == PlannerStatus.UNSUPPORTED


@pytest.mark.real_coverage
async def test_later_rules_still_run_after_the_click():
    """Các luật hỏi khác bỏ qua câu đã có dòng trả lời; loại kỳ nhập vào câu hỏi nên không tắt chúng."""
    run = await analyze_ticket(PlannerTicket(question="chiến dịch chi phí trên 5m 10/2026\nTháng 10/2026"))
    assert run.analysis.suggestions == ["Đúng, 5m là 5 triệu"]
    run = await analyze_ticket(PlannerTicket(question="chi phí Google 3/2026\nTháng 3/2026"))
    assert run.analysis.suggestions[0].startswith("Dữ liệu hiện có từ")


async def test_analyst_sees_nothing_until_the_manager_picks():
    from src.services.ticket_service import LlmPlanner

    service = _service(ready())
    fake: FakePlanner = service._planner
    service._planner = LlmPlanner()
    record = await service.create(TicketCreate(question="chi phí quảng cáo 10/2026"), MGR)
    assert record.ticket.status == "needs_clarification" and record.plan is None
    assert record.error.suggestions == ["Tháng 10/2026", "Tuần 10/2026"]
    service._planner = fake
    record = await service.clarify(record.ticket.ticket_id, ClarificationAnswer(choice="Tháng 10/2026"), MGR)
    assert record.ticket.status == "awaiting_plan_approval"
