"""Test TicketService #133 / #127: chip mang giá trị → đủ slot → Gate 1; proposal dựng từ slot code đọc."""

import json

import pytest

from src.models.schemas import (
    ClarificationAnswer,
    TicketCreate,
)
from src.services import ticket_service
from src.services.ticket_service import (
    InMemoryTicketRepository,
    TicketService,
)
from tests.test_services.ticket_support import ANA, CONFIRM, MATCH_AD_SPEND, MGR, FakeReviser, _clock, _proposal_service

# ----- #133: bấm chip mang giá trị → đủ slot → Gate 1 -----

_ASK_PERIOD = {"status": "needs_clarification", "suggestions": ["Cung cấp kỳ chính, kèm năm."]}
_ASK_METRIC = {"status": "needs_clarification", "suggestions": ["Xác nhận một chỉ số thực tế cần lấy trong kỳ."]}


def _asks_period(metric: str, domains: list[str]) -> dict:
    return {**_ASK_PERIOD, "intent": "query_metric", "metrics": [metric], "domains": domains}


def _ready(metric: str, domains: list[str], **extra) -> dict:
    return {"status": "ready", "intent": "query_metric", "metrics": [metric], "domains": domains, **extra}


def _match(metric: str) -> dict:
    return {"verdict": "match", "metric": metric, "quote": None}


def _scripted_planner_service(*responses: dict) -> TicketService:
    """Build a service whose real Planner reads scripted classifier / verifier outputs in order."""
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    from src.services.ticket_service import LlmPlanner

    outputs = iter(responses)
    llm = RunnableLambda(lambda _: AIMessage(content=json.dumps(next(outputs))))
    return TicketService(InMemoryTicketRepository(), LlmPlanner(llm), report_reviser=FakeReviser(), now=_clock())


_VALUE_CHIP_FLOWS = [
    pytest.param(
        "ROAS bao nhiêu?",
        [
            _ASK_PERIOD,
            _asks_period("reported_roas", ["marketing"]),
            _ready("reported_roas", ["marketing"]), _match("reported_roas"),
        ],
        [
            (["Dùng ROAS đối soát.", "Dùng ROAS báo cáo."], "Dùng ROAS báo cáo."),
            (["Tháng 11/2026", "Tháng 10/2026", "Tháng 9/2026"], "Tháng 11/2026"),
        ],
        "reported_roas", "2026-11",
        id="roas_metric_then_period",
    ),
    pytest.param(
        "Chi phí quảng cáo là bao nhiêu?",
        [_asks_period("ad_spend", ["marketing"]), _ready("ad_spend", ["marketing"]), _match("ad_spend")],
        [(["Tháng 11/2026", "Tháng 10/2026", "Tháng 9/2026"], "Tháng 11/2026")],
        "ad_spend", "2026-11",
        id="ad_spend_period",
    ),
    pytest.param(
        "Tháng 10 thế nào?",
        [
            _ASK_METRIC,
            _asks_period("ad_spend", ["marketing"]),
            _ready("ad_spend", ["marketing"]), _match("ad_spend"),
        ],
        [
            ([
                "Dùng chi phí quảng cáo.", "Dùng doanh thu quy gán quảng cáo.", "Dùng doanh thu đối soát.",
                "Dùng ROAS báo cáo.", "Dùng ROAS đối soát.",
            ], "Dùng chi phí quảng cáo."),
            (["Tháng 10/2026"], "Tháng 10/2026"),
        ],
        "ad_spend", "2026-10",
        id="bare_month_metric_then_year",
    ),
    pytest.param(
        "Chi phí quảng cáo kênh Email tháng 10/2026",
        [
            _ready("ad_spend", ["marketing"], filters={"channels": ["email"]}),
            {"verdict": "other_metric", "metric": "ad_spend", "quote": None},
            _ready("ad_spend", ["marketing"], filters={"channels": ["email"]}), _match("ad_spend"),
        ],
        [(["Dùng chi phí quảng cáo."], "Dùng chi phí quảng cáo.")],
        "ad_spend", "2026-10",
        id="verifier_other_metric_same_as_planner",
    ),
]


@pytest.mark.real_coverage
@pytest.mark.parametrize(("question", "responses", "turns", "metric", "period"), _VALUE_CHIP_FLOWS)
async def test_value_chip_click_reaches_plan_approval(question, responses, turns, metric, period):
    """Kiểm tra mỗi lượt hiện đúng chip giá trị; bấm chip → lượt cuối ra plan đúng metric / kỳ."""
    service = _scripted_planner_service(*responses)
    record = await service.create(TicketCreate(question=question), MGR)
    ticket_id = record.ticket.ticket_id

    for chips, choice in turns:
        assert record.ticket.status == "needs_clarification"
        assert record.error.suggestions == chips
        assert record.error.proposal is None
        record = await service.clarify(ticket_id, ClarificationAnswer(choice=choice), MGR)

    assert record.ticket.status == "awaiting_plan_approval"
    plan = service.get_plan(ticket_id, ANA)
    assert plan.operations[-1].op == "query_metric"
    assert plan.operations[-1].args["metric"] == metric
    assert {query.period for query in plan.queries} == {period}


@pytest.mark.real_coverage
async def test_each_value_chip_click_counts_one_clarification():
    """Kiểm tra mỗi lần bấm chip tính đúng 1 lượt clarifications và nối đúng 1 dòng vào câu cho Planner."""
    service = _scripted_planner_service(
        _ASK_PERIOD,
        _asks_period("reported_roas", ["marketing"]),
        _ready("reported_roas", ["marketing"]), _match("reported_roas"),
    )
    ticket_id = (await service.create(TicketCreate(question="ROAS bao nhiêu?"), MGR)).ticket.ticket_id

    record = await service.clarify(ticket_id, ClarificationAnswer(choice="Dùng ROAS báo cáo."), MGR)
    assert record.ticket.status == "needs_clarification"
    assert record.clarifications == ["Dùng ROAS báo cáo."]

    record = await service.clarify(ticket_id, ClarificationAnswer(choice="Tháng 11/2026"), MGR)
    assert record.ticket.status == "awaiting_plan_approval"
    assert record.clarifications == ["Dùng ROAS báo cáo.", "Tháng 11/2026"]
    assert len(record.clarifications) < ticket_service.MAX_CLARIFICATIONS
    assert record.ticket.question == "ROAS bao nhiêu?"  # câu Manager gõ giữ nguyên


# ----- #127: chip kênh mang giá trị — bấm chip qua service → Planner đọc ra phạm vi kênh, không hỏi lại -----

TRU_QUESTION = "Chi phí quảng cáo tháng 10/2026 tru gg ra"
# LLM đọc ngược "tru gg ra" thành chỉ lấy Google → guard kênh không tin, hỏi lại; chiều kênh mâu thuẫn → không proposal
# (không gọi verifier), chỉ chip.
TRU_MISREAD = {
    "status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
    "filters": {"period_start": "2026-10-01", "period_end": "2026-11-01", "channels": ["Google"],
                "exclude_channels": None},
    "suggestions": [],
}


@pytest.mark.parametrize(
    ("chip", "channels", "excluded"),
    [("Không tính Google", None, ["google"]), ("Tất cả kênh", None, None)],
    ids=["exclude_google", "all_channels"],
)
async def test_clicking_channel_chip_reaches_plan_approval(chip, channels, excluded):
    """Kiểm tra vòng bấm chip: hỏi lại có chip → gửi đúng 1 chip → awaiting_plan_approval, kênh theo chip.

    Lượt 2 LLM vẫn đọc ngược (channels=[Google]) nhưng chip Manager bấm thắng; clarifications giữ dòng chip.
    """
    service = _proposal_service(TRU_MISREAD, MATCH_AD_SPEND, TRU_MISREAD, MATCH_AD_SPEND)
    record = await service.create(TicketCreate(question=TRU_QUESTION), MGR)
    assert record.ticket.status == "needs_clarification"
    assert chip in record.error.suggestions

    record = await service.clarify(record.ticket.ticket_id, ClarificationAnswer(choice=chip), MGR)

    assert record.ticket.status == "awaiting_plan_approval"
    assert (record.plan.params.channels, record.plan.params.exclude_channels) == (channels, excluded)
    assert record.clarifications == [chip]
    assert record.error is None


async def test_tru_include_misread_keeps_llm_reading_chip():
    """Kiểm tra "tru gg ra" bị LLM đọc ngược (channels=[Google]) → không proposal, chip "Chỉ lấy Google" vẫn đứng đầu.

    Chiều kênh mâu thuẫn → không dựng ứng viên, không gọi verifier: LLM giả chỉ trả lượt classify.
    """
    service = _proposal_service(TRU_MISREAD)
    record = await service.create(TicketCreate(question=TRU_QUESTION), MGR)

    assert record.ticket.status == "needs_clarification"
    assert record.error.proposal is None and record.pending_plan is None
    assert record.error.suggestions == ["Chỉ lấy Google", "Không tính Google", "Tất cả kênh"]


async def test_last_clarification_turn_keeps_llm_reading_chip():
    """Kiểm tra "tru gg ra" đọc ngược qua mọi lượt làm rõ: không lượt nào có proposal, chip theo cách hiểu LLM vẫn còn.

    Chiều kênh mâu thuẫn → không có ứng viên, không gọi verifier → LLM giả chỉ trả lượt classify.
    """
    from src.services.ticket_service import MAX_CLARIFICATIONS

    service = _proposal_service(*[TRU_MISREAD] * (MAX_CLARIFICATIONS + 1))
    record = await service.create(TicketCreate(question=TRU_QUESTION), MGR)
    for turn in range(MAX_CLARIFICATIONS):
        assert record.error.proposal is None and record.pending_plan is None
        assert record.error.suggestions == ["Chỉ lấy Google", "Không tính Google", "Tất cả kênh"]
        record = await service.clarify(record.ticket.ticket_id, ClarificationAnswer(choice=f"ý tôi là vậy {turn}"), MGR)

    assert record.ticket.status == "needs_clarification"
    assert record.error.proposal is None
    assert (record.pending_plan, record.pending_bindings) == (None, {})
    assert record.error.suggestions == ["Chỉ lấy Google", "Không tính Google", "Tất cả kênh"]


async def test_llm_gets_folded_question_but_ticket_keeps_original():
    """Kiểm tra bấm chip: Planner và verifier nhận câu 1 dòng đã viết lại; ticket.question / clarifications giữ nguyên.

    Lượt tạo ticket chưa có chip → LLM nhận đúng câu gốc (chỉ normalize "gg" → "Google"), như develop.
    """
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    from src.services.ticket_service import LlmPlanner

    sent = []
    # Lượt tạo: chiều kênh mâu thuẫn → không proposal, không gọi verifier. Lượt chip: chip thắng → READY → verifier.
    queue = iter([TRU_MISREAD, TRU_MISREAD, MATCH_AD_SPEND])

    def reply(messages):
        payload = json.loads(messages[-1].content)
        sent.append(payload.get("ticket", payload))
        return AIMessage(content=json.dumps(next(queue)))

    service = TicketService(InMemoryTicketRepository(), LlmPlanner(RunnableLambda(reply)), now=_clock())
    record = await service.create(TicketCreate(question=TRU_QUESTION), MGR)
    record = await service.clarify(record.ticket.ticket_id, ClarificationAnswer(choice="Không tính Google"), MGR)

    assert [("planner_metric" in payload, payload["question"]) for payload in sent] == [
        (False, "Chi phí quảng cáo tháng 10/2026 không tính Google"),  # "tru gg" gửi LLM dạng loại trừ
        (False, "Chi phí quảng cáo tháng 10/2026, không tính Google"),
        (True, "Chi phí quảng cáo tháng 10/2026, không tính Google"),
    ]
    assert record.ticket.status == "awaiting_plan_approval"
    assert (record.ticket.question, record.clarifications) == (TRU_QUESTION, ["Không tính Google"])
    assert record.plan.params.exclude_channels == ["google"]


# ----- #133: đủ slot mà LLM vẫn hỏi lại → proposal dựng từ slot code đọc (luồng #124) -----

_UNCLEAR = {"verdict": "unclear", "metric": None, "quote": None}

_SLOT_PROPOSAL_FLOWS = [
    pytest.param(
        "Chi phí quảng cáo là bao nhiêu?",
        [
            _asks_period("ad_spend", ["marketing"]),
            _asks_period("ad_spend", ["marketing"]),  # đo LLM thật: bấm chip kỳ xong vẫn hỏi kỳ
            _match("ad_spend"),  # verifier chạy trên ứng viên đề xuất
        ],
        ["Tháng 11/2026"],
        "ad_spend", "2026-11",
        id="ad_spend_after_period_chip",
    ),
    pytest.param(
        "ROAS bao nhiêu?",
        [
            _ASK_PERIOD,
            _asks_period("reported_roas", ["marketing"]),
            _asks_period("reported_roas", ["marketing"]),
            _match("reported_roas"),
        ],
        ["Dùng ROAS báo cáo.", "Tháng 11/2026"],
        "reported_roas", "2026-11",
        id="roas_after_metric_and_period_chips",
    ),
]


@pytest.mark.real_coverage
@pytest.mark.parametrize(("question", "responses", "choices", "metric", "period"), _SLOT_PROPOSAL_FLOWS)
async def test_llm_still_asking_with_full_slots_gets_confirmable_proposal(question, responses, choices, metric, period):
    """Kiểm tra bấm đủ chip mà LLM vẫn hỏi lại → error.proposal từ slot code đọc → [Đúng] → Gate 1 đúng metric / kỳ."""
    service = _scripted_planner_service(*responses)
    record = await service.create(TicketCreate(question=question), MGR)
    ticket_id = record.ticket.ticket_id
    for choice in choices:
        assert record.error.proposal is None
        record = await service.clarify(ticket_id, ClarificationAnswer(choice=choice), MGR)

    assert record.ticket.status == "needs_clarification"
    assert record.error.proposal is not None
    assert record.error.proposal.slots.metric == metric

    record = await service.clarify(ticket_id, CONFIRM, MGR)  # không còn phản hồi LLM nào: gọi thêm là StopIteration

    assert record.ticket.status == "awaiting_plan_approval"
    plan = service.get_plan(ticket_id, ANA)
    assert plan.operations[-1].args["metric"] == metric
    assert {query.period for query in plan.queries} == {period}
    assert (plan.params.channels, plan.params.exclude_channels) == (None, None)


@pytest.mark.real_coverage
@pytest.mark.parametrize(
    ("question", "verifier"),
    [
        pytest.param("Chi phí quảng cáo kênh Google là bao nhiêu?", None, id="channel_named"),
        pytest.param("Chi phí quảng cáo so với tháng trước là bao nhiêu?", None, id="comparison_word"),
        pytest.param("Chi phí quảng cáo là bao nhiêu?", _UNCLEAR, id="verifier_rejects_candidate"),
    ],
)
async def test_full_slots_without_safe_proposal_keep_llm_ask_back(question, verifier):
    """Kiểm tra câu có kênh / từ so sánh, hoặc verifier bác ứng viên → không proposal, giữ lời hỏi lại của LLM."""
    responses = [_asks_period("ad_spend", ["marketing"]), _asks_period("ad_spend", ["marketing"])]
    service = _scripted_planner_service(*responses, *([verifier] if verifier else []))
    ticket_id = (await service.create(TicketCreate(question=question), MGR)).ticket.ticket_id

    record = await service.clarify(ticket_id, ClarificationAnswer(choice="Tháng 11/2026"), MGR)

    assert record.ticket.status == "needs_clarification"
    assert record.error.proposal is None
    assert record.error.suggestions == _ASK_PERIOD["suggestions"]
    assert (record.plan, record.pending_plan) == (None, None)
