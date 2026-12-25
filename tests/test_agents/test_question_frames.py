"""Nhớ khung câu, code thay kỳ (src/agents/question_frames.py, issue #4)."""

import json
from datetime import date
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents import question_frames
from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.planner import PlannerTicket, analyze_ticket, forget_question
from src.agents.query_registry import DOMAIN_REGISTRY
from src.agents.question_frames import FRAMES, RamFrameStore, read_frame

MANAGER = RetrievalScope("manager", DOMAIN_REGISTRY)
TOP3 = "top 3 chiến dịch chi phí quảng cáo cao nhất tháng {}/2026"


def rank(month, **over):
    return {"status": "ready", "intent": "rank_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
            "filters": {"grain": "month", "period_start": f"2026-{month:02}-01", "period_end": f"2026-{month + 1:02}-01"},
            "ranking": {"limit": 3, "direction": "desc"}, "suggestions": [], **over}


ASK = {"status": "needs_clarification", "intent": None, "domains": [], "metrics": [], "filters": None, "suggestions": ["Bạn muốn xem gì?"]}


@pytest.fixture(autouse=True)
def frames_on(monkeypatch):
    monkeypatch.setenv("PLANNER_QUESTION_FRAMES", "1")
    FRAMES.attach_store(None)
    yield
    FRAMES.attach_store(None)


@pytest.fixture
def llm(monkeypatch):
    """LLM thật bị thay bằng danh sách câu trả lời; `llm.ainvoke.await_count` = số lần bị gọi."""
    client = Mock(ainvoke=AsyncMock())
    client.says = lambda *answers: setattr(client.ainvoke, "side_effect", [AIMessage(content=json.dumps(a)) for a in answers])
    monkeypatch.setattr("src.agents.planner.get_llm", lambda *a, **k: Mock(bind=Mock(return_value=client)))
    return client


async def ask(question, scope=MANAGER, **ticket):
    return (await analyze_ticket(PlannerTicket(question=question, **ticket), knowledge_scope=scope)).analysis


async def test_other_month_needs_no_llm_and_gets_its_own_period(llm):
    llm.says(rank(10))
    first = await ask(TOP3.format(10))
    second = await ask(TOP3.format(9))
    assert llm.ainvoke.await_count == 1
    assert (second.filters.period_start, second.filters.period_end) == (date(2026, 9, 1), date(2026, 10, 1))
    same = {"filters": first.filters}
    assert second.model_copy(update=same) == first


async def test_other_ways_to_write_the_month_are_the_same_frame(llm):
    llm.says(rank(10))
    await ask(TOP3.format(10))
    for typed in ("t9/26", "T9/2026", "tháng 9 năm 2026", "thang 9/2026"):
        assert (await ask(f"top 3 chiến dịch chi phí quảng cáo cao nhất {typed}")).filters.period_start == date(2026, 9, 1)
    assert llm.ainvoke.await_count == 1


async def test_flag_off_asks_the_llm_every_time(llm, monkeypatch):
    monkeypatch.setenv("PLANNER_QUESTION_FRAMES", "0")
    llm.says(rank(10), rank(9))
    await ask(TOP3.format(10))
    await ask(TOP3.format(9))
    assert llm.ainvoke.await_count == 2


async def test_injected_llm_never_touches_the_memory(llm):
    fake = Mock(ainvoke=AsyncMock(return_value=AIMessage(content=json.dumps(rank(10)))))
    await analyze_ticket(PlannerTicket(question=TOP3.format(10)), llm=fake, knowledge_scope=MANAGER)
    llm.says(rank(9))
    await ask(TOP3.format(9))
    assert llm.ainvoke.await_count == 1


async def test_only_ready_answers_are_remembered(llm):
    llm.says(ASK, ASK)
    await ask("tình hình chiến dịch tháng 10/2026 ra sao")
    await ask("tình hình chiến dịch tháng 9/2026 ra sao")
    assert llm.ainvoke.await_count == 2


async def test_answer_whose_period_differs_from_the_code_is_not_remembered(llm):
    llm.says(rank(8), rank(9))  # LLM đọc nhầm tháng 8 cho câu tháng 10
    assert (await ask(TOP3.format(10))).filters.period_start == date(2026, 10, 1)
    await ask(TOP3.format(9))
    assert llm.ainvoke.await_count == 2


@pytest.mark.real_coverage
async def test_month_without_data_is_asked_back_without_the_llm(llm):
    llm.says(rank(10))
    await ask(TOP3.format(10))
    analysis = await ask(TOP3.format(5))
    assert analysis.status == "needs_clarification" and "08/2026" in analysis.suggestions[0]
    assert llm.ainvoke.await_count == 1


async def test_amount_of_the_manager_is_put_back_per_question(llm):
    spend = rank(10, intent="query_metric", ranking=None, metric_scope="total")
    match = {"verdict": "match", "metric": "ad_spend", "quote": None}
    llm.says(spend, match)
    first = await ask("Tính chi phí quảng cáo tháng 10/2026 trừ đi 20 triệu")
    second = await ask("Tính chi phí quảng cáo tháng 9/2026 trừ đi 5 triệu")
    third = await ask("Tính chi phí quảng cáo tháng 8/2026")
    assert [a.amount and int(a.amount.amount) for a in (first, second, third)] == [20_000_000, 5_000_000, None]
    assert llm.ainvoke.await_count == 2


async def test_other_scope_model_or_grain_reads_again(llm, monkeypatch):
    llm.says(*[rank(9)] * 4)
    await ask(TOP3.format(9))
    await ask(TOP3.format(9), scope=RetrievalScope("analyst", DOMAIN_REGISTRY))
    await ask(TOP3.format(9), grain="month")
    monkeypatch.setenv("PLANNER_CODE_DECIDES", "0")
    await ask(TOP3.format(9))
    assert llm.ainvoke.await_count == 4


async def test_forgotten_frame_is_read_again(llm):
    llm.says(rank(10), rank(9))
    await ask(TOP3.format(10))
    await forget_question(PlannerTicket(question="top 3 chiến dịch chi phí quảng cáo cao nhất t10/26"))
    await ask(TOP3.format(9))
    assert llm.ainvoke.await_count == 2


async def test_broken_store_falls_back_to_the_llm(llm):
    FRAMES.attach_store(Mock(get=Mock(side_effect=OSError), put=Mock(side_effect=OSError), forget=Mock(side_effect=OSError)))
    llm.says(rank(10))
    assert (await ask(TOP3.format(10))).status == "ready"
    await forget_question(PlannerTicket(question=TOP3.format(10)))


async def test_guard_still_speaks_first(llm, monkeypatch):
    llm.says(rank(10), rank(9))
    await ask(TOP3.format(10))
    monkeypatch.setattr(question_frames, "run_pre_llm_guards", lambda *_: object())  # luật mới thêm sau khi đã nhớ
    await ask(TOP3.format(9))
    assert llm.ainvoke.await_count == 2


@pytest.mark.parametrize("question", [
    "chi phí quảng cáo tháng 10",  # thiếu năm
    "chi phí quảng cáo tuần 36/2026", "chi phí quảng cáo quý 3/2026", "chi phí quảng cáo năm 2026",
    "chi phí quảng cáo từ 01/10/2026 đến 31/10/2026",
    "so chi phí tháng 9/2026 với tháng 10/2026", "chi phí từ tháng 8 đến tháng 10/2026", "chi phí tháng 9 và 10/2026",
    "chi phí tháng 10/2026 so với tháng trước", "chi phí 3 tháng gần nhất tính tới tháng 10/2026",
    "chi phí tháng 10/2026, thêm cả 9/26", "chi phí tháng 10/2026 của kế hoạch 2025",
])
def test_questions_without_exactly_one_clear_month_have_no_frame(question):
    assert read_frame(PlannerTicket(question=question)) is None


def test_period_hint_has_no_frame_and_answer_lines_stay_apart():
    assert read_frame(PlannerTicket(question="chi phí tháng 10/2026", period_hint="2026-10")) is None
    one, two = (read_frame(PlannerTicket(question=q)) for q in ("ROAS tháng 10/2026\nDùng ROAS báo cáo.", "ROAS tháng 10/2026 Dùng ROAS báo cáo."))
    assert one.key != two.key


def test_ram_store_drops_the_least_used_frame():
    store = RamFrameStore(max_frames=2)
    store.put("a", "v", "1")
    store.put("b", "v", "2")
    store.get("a", "v")
    store.put("c", "v", "3")
    assert [store.get(k, "v") for k in "abc"] == ["1", None, "3"]
    store.put("a", "w", "4")
    store.forget("a")
    assert store.get("a", "v") is store.get("a", "w") is None
