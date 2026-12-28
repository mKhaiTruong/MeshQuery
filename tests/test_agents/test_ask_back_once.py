"""Hỏi lại không thừa: điều Manager đã nói (kỳ, số lượng, kênh) thì không hỏi nữa — mỗi ticket chỉ có 3 lượt trả lời.

Các ca lấy từ lượt thử LLM thật 2026-12-23: LLM đọc đúng slot, chính code hỏi thừa.
"""

import json

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from src.agents.planner import PlannerTicket, analyze_ticket, replace_uncovered_period
from src.agents.planner_metrics import named_metrics
from src.agents.question_aliases import normalize_question
from src.models.schemas import ClarificationAnswer, TicketCreate
from src.services.ticket_records import InMemoryTicketRepository
from src.services.ticket_service import LlmPlanner, TicketService
from tests.test_services.ticket_support import MGR

pytestmark = pytest.mark.real_coverage
MATCH = '{"verdict": "match", "metric": "%s", "quote": null}'


def _slots(status, intent, metric, domains, start=None, end=None, **extra):
    return {"status": status, "intent": intent, "metrics": [metric], "domains": domains,
            "filters": {"grain": "month", "period_start": start, "period_end": end}, **extra}


def _service(*replies):
    """TicketService với LLM trả lần lượt ``replies``; lượt verifier (prompt khác) luôn "match"."""
    queue, seen = list(replies), []

    def answer(messages):
        if "verdict" in messages[0].content and "quote" in messages[0].content:
            return AIMessage(content=MATCH % next(m for m in reversed(seen)))
        reply = queue.pop(0)
        seen.append((reply.get("metrics") or [None])[0])
        return AIMessage(content=json.dumps(reply))

    return TicketService(InMemoryTicketRepository(), LlmPlanner(RunnableLambda(answer)))


OCT = ("2026-10-01", "2026-11-01")
RANK = {"ranking": {"limit": 1, "direction": "desc"}}


async def test_month_said_first_is_proposed_after_the_metric_chip():
    """ "doanh thu tháng 10" → chọn chỉ số → đề xuất 10/2026 (trước: hỏi lại "Cung cấp kỳ chính, kèm năm.")."""
    service = _service(
        {"status": "needs_clarification", "suggestions": ["Doanh thu nào?"]},
        _slots("ready", "query_metric", "attributed_revenue", ["marketing"], *OCT, metric_scope="total"),
    )
    record = await service.create(TicketCreate(question="doanh thu tháng 10 bao nhiêu"), MGR)
    record = await service.clarify(
        record.ticket.ticket_id, ClarificationAnswer(choice="Dùng doanh thu quy gán quảng cáo."), MGR)
    assert record.error.message == "Ý bạn là: doanh thu quy gán quảng cáo tháng 10/2026?"
    assert record.error.suggestions == ["Tháng 10/2026"]
    record = await service.clarify(record.ticket.ticket_id, ClarificationAnswer(confirm=True), MGR)
    assert record.ticket.status == "awaiting_plan_approval"


async def test_which_campaign_spent_most_asks_only_the_month():
    """ "campaign nào chi nhiều nhất?" → chip tháng → Gate 1; LLM hỏi thêm kênh / số lượng thì code bỏ qua."""
    asks = ["Vui lòng cung cấp khoảng thời gian để phân tích."]
    service = _service(
        _slots("needs_clarification", "rank_metric", "ad_spend", ["marketing"], **RANK, suggestions=asks),
        _slots("needs_clarification", "rank_metric", "ad_spend", ["marketing"], *OCT,
               ranking={"limit": None, "direction": "desc"}, suggestions=["Kênh quảng cáo nào?"]),
    )
    record = await service.create(TicketCreate(question="campaign nào chi nhiều nhất?"), MGR)
    assert record.error.suggestions == ["Tháng 11/2026", "Tháng 10/2026", "Tháng 9/2026"]
    record = await service.clarify(record.ticket.ticket_id, ClarificationAnswer(choice="Tháng 10/2026"), MGR)
    assert record.ticket.status == "awaiting_plan_approval"


async def test_proposal_names_the_ranking_not_only_the_metric():
    service = _service(_slots("ready", "rank_metric", "ad_spend", ["marketing"], *OCT, **RANK))
    record = await service.create(TicketCreate(question="campaign nào chi nhiều nhất tháng 10"), MGR)
    assert record.error.message == "Ý bạn là: chiến dịch nào có chi phí quảng cáo cao nhất tháng 10/2026?"


async def test_proposal_names_the_threshold():
    service = _service(_slots("ready", "filter_metric", "ad_spend", ["marketing"], *OCT))
    record = await service.create(TicketCreate(question="chiến dịch có chi phí quảng cáo trên 5 triệu tháng 10"), MGR)
    assert record.error.message == "Ý bạn là: các chiến dịch có chi phí quảng cáo trên 5.000.000đ tháng 10/2026?"


async def test_period_picked_after_the_coverage_notice_replaces_the_old_one():
    seen = []

    def answer(messages):
        seen.append(messages[-1].content)
        reply = _slots("ready", "query_metric", "reported_roas", ["marketing"], "2026-09-01", "2026-10-01", metric_scope="total")
        return AIMessage(content=json.dumps(reply) if len(seen) == 1 else MATCH % "reported_roas")

    ticket = PlannerTicket(question="ROAS báo cáo tháng 5/2026\ntháng 9/2026")
    analysis = (await analyze_ticket(ticket, llm=RunnableLambda(answer))).analysis
    assert "5/2026" not in seen[0]
    assert analysis.status == "ready" and str(analysis.filters.period_start) == "2026-09-01"


@pytest.mark.parametrize(("wording", "scope"), [("theo camp", "campaign"), ("từng campaign", "campaign"), ("tổng", "total")])
async def test_camp_means_campaign(wording, scope):
    """ "theo camp" từng bị bỏ qua: app trả 1 số tổng mà không báo gì (human ladder Q25)."""
    reply = _slots("ready", "query_metric", "reconciled_revenue", ["sales"], *OCT)
    llm = RunnableLambda(lambda m: AIMessage(
        content=MATCH % "reconciled_revenue" if "quote" in m[0].content and "verdict" in m[0].content else json.dumps(reply)))
    analysis = (await analyze_ticket(PlannerTicket(question=f"doanh thu thuần {wording} t10/2026"), llm=llm)).analysis
    assert analysis.status == "ready" and analysis.metric_scope == scope


@pytest.mark.parametrize("question", [
    "ROAS báo cáo tháng 9/2026\ntháng 10/2026",  # kỳ cũ có dữ liệu → không tự bỏ
    "so sánh ROAS báo cáo tháng 5/2026\ntháng 9/2026",  # có ý so sánh
    "ROAS báo cáo tháng 5/2026\nso với tháng 9/2026",
    "ROAS báo cáo tháng 5/2026 và tháng 6/2026\ntháng 9/2026",  # 2 kỳ cũ: không rõ thay kỳ nào
    "ROAS báo cáo tháng 5/2026\nDùng ROAS báo cáo.",
    "ROAS báo cáo tháng 5/2026",
])
def test_period_is_kept_when_not_clearly_replaced(question):
    assert replace_uncovered_period(question) == question


@pytest.mark.parametrize(("answer", "expected"), [
    # Vừa được báo "dữ liệu có từ 08/2026 đến 11/2026" nên "Tháng 10" là 10/2026, không hỏi năm nữa (Khuê 2026-12-25).
    ("Tháng 10", "ROAS báo cáo tháng 10/2026"), ("t10 nhé", "ROAS báo cáo tháng 10/2026"), ("thang 10 di", "ROAS báo cáo tháng 10/2026"),
    ("tháng 9/2026", "ROAS báo cáo tháng 9/2026"), ("10/2026", "ROAS báo cáo tháng 10/2026"),
    ("tháng 10, bỏ Google", "ROAS báo cáo tháng 10/2026\ntháng 10/2026, bỏ Google"),
    ("tháng 5", "ROAS báo cáo tháng 5"),  # dữ liệu không có tháng 5: không tự thêm năm
    ("tháng 10 và 11", "ROAS báo cáo tháng 10\ntháng 10 và 11"),  # nêu 2 tháng: không được rút còn tháng 10
])
def test_period_answer_replaces_the_uncovered_one(answer, expected):
    assert _period_answer(f"ROAS báo cáo tháng 5/2026\n{answer}") == expected


@pytest.mark.parametrize(("question", "answer", "expected"), [
    ("chi phí tháng 10", "à thôi tháng 11/2026 đi", "chi phí tháng 11/2026"),
    ("chi phí tháng 9", "nhầm, tháng 10/2026", "chi phí tháng 10/2026"),
    ("chi phí tháng 11", "à không, t9/2026", "chi phí tháng 9/2026"),
    ("chi phí tháng 10", "à tháng 11 cơ", "chi phí tháng 11/2026"),  # dữ liệu chỉ có 1 tháng 11
    ("chi phí tuần 41", "lộn, tuần 42/2026", "chi phí tuần 42/2026"),
    ("ROAS tháng 8\nDùng ROAS báo cáo.", "đổi sang tháng 10/2026", "ROAS tháng 10/2026\nDùng ROAS báo cáo."),
])
def test_another_period_replaces_the_one_that_lacked_its_year(question, answer, expected):
    """ "à thôi tháng 11/2026 đi" từng bị hỏi lại "Tháng 10/2026?" mãi (poc/2026-12-27-changed-period)."""
    assert replace_uncovered_period(normalize_question(f"{question}\n{answer}")).replace("t9/", "tháng 9/") == expected


@pytest.mark.parametrize(("question", "answer"), [
    ("chi phí tháng 10", "tháng 10/2026"),  # chỉ thêm năm: đường cũ
    ("chi phí tháng 10", "không tháng 9/2026"),
    ("chi phí tháng 10", "không phải tháng 9/2026"),
    ("chi phí tháng 10", "và tháng 11/2026"),
    ("chi phí tháng 10", "trừ tháng 11/2026"),
    ("chi phí tháng 10", "tuần 42/2026"),
    ("chi phí tháng 10", "hình như tháng 11/2026 cao hơn"),
    ("so sánh chi phí tháng 10", "tháng 9/2026"),
    ("xu hướng chi phí từ tháng 8", "tháng 11/2026"),
    ("chi phí từ tháng 8", "tháng 11/2026"),
    ("chi phí đầu tháng 10", "tháng 11/2026"),
])
def test_a_second_period_that_adds_or_excludes_is_not_a_replacement(question, answer):
    text = f"{question}\n{answer}"
    assert replace_uncovered_period(text) == text


def _period_answer(question):
    text = replace_uncovered_period(normalize_question(question))
    return text if text.count("\n") else text.replace("Tháng", "tháng")


async def test_unit_chip_then_a_month_without_year_needs_no_more_questions():
    """Ca Khuê gặp trên UI: "dt quy gan 3/2026" → Tháng 3/2026 → (dữ liệu từ 08 đến 11/2026) → "Tháng 10"."""
    seen = []

    def answer(messages):
        seen.append(messages[-1].content)
        reply = _slots("ready", "query_metric", "attributed_revenue", ["marketing"], *OCT, metric_scope="total")
        return AIMessage(content=json.dumps(reply) if len(seen) == 1 else MATCH % "attributed_revenue")

    ticket = PlannerTicket(question="dt quy gan 3/2026\nTháng 3/2026\nTháng 10")
    analysis = (await analyze_ticket(ticket, llm=RunnableLambda(answer))).analysis
    assert json.loads(seen[0])["question"] == "doanh thu quy gán tháng 10/2026"  # đúng câu như khi gõ đủ từ đầu
    assert analysis.status == "ready" and str(analysis.filters.period_start) == "2026-10-01"


@pytest.mark.parametrize(("question", "metrics"), [
    ("doanh thu thuần tháng 10/2026", {"reconciled_revenue"}),
    ("ROAS thật tháng 10/2026", {"reconciled_roas"}),
    ("ROAS thật sự thế nào", set()),
    ("doanh thu tháng 10/2026", set()),  # trơn → vẫn phải hỏi quy gán hay đối soát
    ("campaign nào chi nhiều nhất", {"ad_spend"}),
    ("chiến dịch nào chi ít nhất 5 triệu", set()),
])
def test_everyday_metric_wording(question, metrics):
    assert named_metrics(question) == metrics
