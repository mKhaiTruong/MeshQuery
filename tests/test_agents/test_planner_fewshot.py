"""Few-shot search starts early (overlaps guards / junk gate) and stays within its budget."""

import asyncio
import json
from time import perf_counter
from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage

from src.agents import input_shift, planner, planner_fewshot
from src.agents.example_retriever import PlannerExample, format_examples
from src.agents.planner import PlannerTicket, analyze_ticket
from src.agents.question_aliases import normalize_question
from src.services.pipeline_monitor import MONITOR

_BANK = [
    PlannerExample("ex_roas_gap", "Campaign nào Reported ROAS cao, Reconciled ROAS thấp?", None, '{"status":"ready"}'),
    PlannerExample("ex_roas_fb", "ROAS gap tháng 7, ngoại trừ Facebook", None, '{"status":"ready"}'),
]
_READY = {
    "status": "ready",
    "intent": "UC03",
    "domains": ["marketing", "sales"],
    "metrics": ["reported_roas", "reconciled_roas"],
    "filters": {"period_start": "2026-10-01", "period_end": "2026-11-01"},
}
_QUESTION = "Tháng 10/2026, campaign nào Reported ROAS cao nhưng Reconciled ROAS thấp?"


class FakeRetriever:
    """Returns ``_BANK`` after ``delay`` seconds (or raises ``error``); records each call."""

    def __init__(self, delay=0.0, error=None, top_score=0.9):
        self.delay, self.error, self.calls, self.top_score = delay, error, [], top_score

    async def search(self, question, *, k, max_per_group, non_ready_top_only, on_top_score=None):
        if on_top_score is not None:
            on_top_score(self.top_score)
        self.calls.append({"question": question, "k": k, "max_per_group": max_per_group,
                           "non_ready_top_only": non_ready_top_only, "at": perf_counter()})
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return list(_BANK)


def provider(*outputs):
    return Mock(ainvoke=AsyncMock(side_effect=[AIMessage(content=json.dumps(o)) for o in outputs]))


def _system_content(client):
    return client.ainvoke.await_args_list[0].args[0][0].content


def _with_examples():
    return f"{planner._prompt()}\n\n{planner._RAG_HEADING}\n\n{format_examples(_BANK)}"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("PLANNER_CODE_DECIDES", "0")  # compare the system prompt verbatim
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    monkeypatch.setenv("PLANNER_JUNK_FILTER", "0")
    MONITOR.reset()
    yield
    MONITOR.reset()


def _rag_counts():
    return MONITOR.snapshot().get(planner_fewshot.STAGE, {})


async def test_prompt_text_unchanged_and_query_is_normalized_question():
    retriever, client = FakeRetriever(), provider(_READY)

    await analyze_ticket(PlannerTicket(question=_QUESTION), llm=client, retriever=retriever)

    assert _system_content(client) == _with_examples()  # snapshot: same text as before the early start
    expected_query = planner._expand_short_years(
        planner.resolve_this_year(normalize_question(_QUESTION), planner.as_of_date().year)
    )
    [call] = retriever.calls
    assert call["question"] == expected_query
    assert (call["k"], call["max_per_group"], call["non_ready_top_only"]) == (4, 2, True)
    assert _rag_counts() == {"applied": 1}


@pytest.mark.parametrize(("score", "zone"), [(0.3, "low"), (0.5, "mid"), (0.9, "high")])
async def test_top_score_is_counted_as_input_shift_zone(score, zone):
    await analyze_ticket(PlannerTicket(question=_QUESTION), llm=provider(_READY), retriever=FakeRetriever(top_score=score))
    assert MONITOR.snapshot().get(input_shift.STAGE) == {zone: 1}
    assert _rag_counts() == {"applied": 1}  # tín hiệu không đổi kết quả few-shot


async def test_search_overlaps_slow_junk_gate(monkeypatch):
    # Search 0.3 s + junk gate 0.3 s: run concurrently → examples applied, ticket not delayed by the sum.
    monkeypatch.setenv("PLANNER_JUNK_FILTER", "1")
    junk_finished = []

    async def slow_junk(question):
        await asyncio.sleep(0.3)
        junk_finished.append(perf_counter())
        return None

    monkeypatch.setattr("src.agents.planner.junk_input_issue", slow_junk)
    retriever, client = FakeRetriever(delay=0.3), provider(_READY)

    started = perf_counter()
    await analyze_ticket(PlannerTicket(question=_QUESTION), llm=client, retriever=retriever)
    elapsed = perf_counter() - started

    assert retriever.calls[0]["at"] < junk_finished[0] - 0.2  # search was running while the junk gate waited
    assert _system_content(client) == _with_examples()
    assert elapsed < 0.55, elapsed  # sequential would be ≥ 0.6 s


async def test_budget_counts_from_search_start(monkeypatch):
    # Junk gate eats the whole budget: the Planner does not wait a second full budget for few-shot.
    monkeypatch.setenv("PLANNER_JUNK_FILTER", "1")
    monkeypatch.setattr("src.agents.planner._RAG_EXAMPLES_TIMEOUT_SECONDS", 0.1)

    async def slow_junk(question):
        await asyncio.sleep(0.15)
        return None

    monkeypatch.setattr("src.agents.planner.junk_input_issue", slow_junk)
    client = provider(_READY)

    started = perf_counter()
    await analyze_ticket(PlannerTicket(question=_QUESTION), llm=client, retriever=FakeRetriever(delay=0.3))

    assert perf_counter() - started < 0.4
    assert _system_content(client) == planner._prompt()
    assert _rag_counts() == {"timeout": 1}
    await _drain()


async def test_timeout_uses_base_prompt_and_records_timeout(monkeypatch, caplog):
    monkeypatch.setattr("src.agents.planner._RAG_EXAMPLES_TIMEOUT_SECONDS", 0.05)
    client = provider(_READY)

    run = await analyze_ticket(PlannerTicket(question=_QUESTION), llm=client, retriever=FakeRetriever(delay=0.3))

    assert run.analysis.status == "ready"
    assert _system_content(client) == planner._prompt()
    assert _rag_counts() == {"timeout": 1}
    assert "planner_rag_retrieval_timeout" in caplog.text
    await _drain()


async def test_search_error_uses_base_prompt_and_records_error():
    client = provider(_READY)

    await analyze_ticket(PlannerTicket(question=_QUESTION), llm=client, retriever=FakeRetriever(error=RuntimeError("x")))

    assert _system_content(client) == planner._prompt()
    assert _rag_counts() == {"error": 1}


async def test_early_guard_return_hands_search_to_background(caplog):
    # Forecast guard answers before the LLM: the pending search finishes in background, no leak / warning.
    retriever = FakeRetriever(delay=0.1, error=RuntimeError("late failure"))

    run = await analyze_ticket(PlannerTicket(question="Dự báo chi phí quảng cáo tháng sau"), retriever=retriever)

    assert run.analysis.status == "unsupported"
    assert len(planner_fewshot._background_searches) == 1
    await _drain()
    assert len(retriever.calls) == 1
    assert not planner_fewshot._background_searches
    assert "Task exception was never retrieved" not in caplog.text
    assert _rag_counts() == {}  # not consumed → not counted as a miss


async def test_flag_off_starts_no_search(monkeypatch):
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "0")
    retriever, client = FakeRetriever(), provider(_READY)

    await analyze_ticket(PlannerTicket(question=_QUESTION), llm=client, retriever=retriever)

    assert retriever.calls == []
    assert planner._start_example_search(_QUESTION, retriever) is None
    assert _system_content(client) == planner._prompt()
    assert _rag_counts() == {}


async def _drain():
    for _ in range(40):
        if not planner_fewshot._background_searches:
            return
        await asyncio.sleep(0.05)
    for task in list(planner_fewshot._background_searches):
        task.cancel()
    await asyncio.sleep(0)
