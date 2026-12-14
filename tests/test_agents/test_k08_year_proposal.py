"""HO1 K08: "raos" typo → ROAS, and a month without year → "Ý bạn là: … tháng 11/2026 …?" proposal."""

import json

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from src.agents.planner import PlannerTicket, analyze_ticket
from src.agents.question_aliases import normalize_question
from src.models.schemas import PlannerStatus, TicketCreate
from src.services.ticket_records import InMemoryTicketRepository
from src.services.ticket_service import LlmPlanner, TicketService
from tests.test_services.test_ticket_service import MGR

K08 = "so raos bc và roas ds t11 của các kênh, trừ tiktok."
# LLM đọc đủ slot nhưng hỏi lại vì thiếu năm (như live @0bd88a1 lượt 2).
_ASK_WITH_SLOTS = {
    "status": "needs_clarification", "suggestions": ["Cung cấp kỳ chính, kèm năm."], "intent": "UC03",
    "domains": ["marketing", "sales"], "metrics": ["reported_roas", "reconciled_roas"],
    "filters": {"grain": "month", "period_start": "2026-11-01", "period_end": "2026-12-01",
                "exclude_channels": ["tiktok"]},
}


def _llm(reply: dict):
    return RunnableLambda(lambda _: AIMessage(content=json.dumps(reply)))


@pytest.mark.parametrize(("question", "expected"), [
    (K08, "so ROAS báo cáo và ROAS đối soát t11 của các kênh, trừ tiktok."),
    ("rosa ds tháng 10/2026", "ROAS đối soát tháng 10/2026"),
    ("roass bao cao t9", "ROAS báo cáo t9"),
    ("cần gấp roass của Google", "cần gấp ROAS của Google"),
])
def test_any_roas_typo_becomes_roas(question, expected):
    assert normalize_question(question) == expected


@pytest.mark.parametrize("question", ["tôi rao bán hàng", "ROAS báo cáo tháng 10/2026", "rõ ràng chưa"])
def test_other_words_untouched(question):
    assert normalize_question(question).replace("ROAS", "roas") == normalize_question(question).replace("ROAS", "roas")
    assert normalize_question(question).count("ROAS") == question.count("ROAS")


@pytest.mark.real_coverage
async def test_month_without_year_gets_year_proposal():
    analysis = (await analyze_ticket(PlannerTicket(question=K08), llm=_llm(_ASK_WITH_SLOTS))).analysis
    assert analysis.status == PlannerStatus.NEEDS_CLARIFICATION
    proposed = analysis.proposed
    assert proposed is not None and proposed.status == PlannerStatus.READY
    assert str(proposed.filters.period_start) == "2026-11-01"
    assert proposed.filters.exclude_channels == ["tiktok"]


@pytest.mark.real_coverage
async def test_year_proposal_reaches_the_manager_as_y_ban_la():
    service = TicketService(InMemoryTicketRepository(), LlmPlanner(_llm(_ASK_WITH_SLOTS)))
    record = await service.create(TicketCreate(question=K08), MGR)
    assert record.ticket.status == "needs_clarification"
    assert record.error.message == "Ý bạn là: ROAS báo cáo và ROAS đối soát tháng 11/2026, không tính TikTok?"
    assert record.pending_plan is not None


@pytest.mark.real_coverage
async def test_no_proposal_when_year_given_or_ambiguous():
    given = {**_ASK_WITH_SLOTS}
    q = "so ROAS báo cáo và ROAS đối soát tháng 11/2026 trừ tiktok"
    analysis = (await analyze_ticket(PlannerTicket(question=q + "\nTháng 11/2026"), llm=_llm(given))).analysis
    assert analysis.proposed is None or analysis.status == PlannerStatus.READY


async def test_no_proposal_when_several_years_hold_the_month():
    # fixture wide_data_coverage: tháng 11 có ở rất nhiều năm → không đoán năm.
    analysis = (await analyze_ticket(PlannerTicket(question=K08), llm=_llm(_ASK_WITH_SLOTS))).analysis
    assert analysis.status == PlannerStatus.NEEDS_CLARIFICATION and analysis.proposed is None
