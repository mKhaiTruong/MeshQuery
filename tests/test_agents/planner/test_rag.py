"""Planner: RAG few-shot (PLANNER_RAG_EXAMPLES) và business context (PLANNER_RAG_ENABLED)."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from src.agents.agentic_rag.planner_context import CONTEXT_INSTRUCTIONS, RetrievalTrace
from src.agents.example_retriever import ExampleRetriever, PlannerExample, format_examples
from src.agents.planner import (
    _prompt,
    analyze_ticket,
)
from tests.test_agents.planner.support import provider

# --- PLANNER_RAG_EXAMPLES: retrieved few-shot examples appended to the system prompt ---

_RAG_AXES = ("roas", "tuần", "facebook", "chi phí")


async def _keyword_embed(texts):
    """Fake embedder: one axis per keyword count, no API call."""
    return [[float(text.casefold().count(axis)) for axis in _RAG_AXES] for text in texts]


async def _failing_embed(texts):
    raise RuntimeError("embedding provider down")


_RAG_BANK = (
    PlannerExample("ex_roas_gap", "Campaign nào Reported ROAS cao, Reconciled ROAS thấp?", None, '{"status":"ready"}'),
    PlannerExample("ex_roas_fb", "ROAS gap tháng 7, ngoại trừ Facebook", None, '{"status":"ready"}'),
    PlannerExample("ex_roas_week", "So sánh ROAS tuần 1 với tuần 2", "week", '{"status":"ready"}'),
    PlannerExample("ex_roas_spend", "ROAS và chi phí tháng 5", None, '{"status":"ready"}'),
    PlannerExample("ex_spend_fb", "Chi phí Facebook tháng 6", None, '{"status":"ready"}'),
)


def _system_content(client):
    return client.ainvoke.await_args_list[0].args[0][0].content


async def test_rag_flag_off_keeps_base_prompt(ticket, ready, monkeypatch):
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "0")
    client = provider(ready)
    retriever = ExampleRetriever(_RAG_BANK, AsyncMock(side_effect=_keyword_embed))

    run = await analyze_ticket(ticket, llm=client, retriever=retriever)

    assert run.analysis.status == "ready"
    assert _system_content(client) == _prompt()
    retriever._embed.assert_not_awaited()  # flag off: no embedding call at all


async def test_rag_flag_on_appends_top_k_examples(ticket, ready, monkeypatch):
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    monkeypatch.setenv("PLANNER_RAG_MAX_PER_GROUP", "0")  # plain top-k
    client = provider(ready)
    retriever = ExampleRetriever(_RAG_BANK, _keyword_embed)

    run = await analyze_ticket(ticket, llm=client, retriever=retriever)

    expected = await retriever.search(ticket.question, k=4)
    assert run.analysis.status == "ready"
    assert [example.id for example in expected][:1] == ["ex_roas_gap"]  # pure-ROAS question ranks first
    assert "ex_spend_fb" not in {example.id for example in expected}  # 5th, ROAS-free example is cut by k=4
    assert _system_content(client) == f"{_prompt()}\n\nVí dụ gần nhất với Ticket này:\n\n{format_examples(expected)}"


_RAG_MIXED_BANK = (
    PlannerExample("ex_ready", "ROAS gap tháng 7", None, '{"status":"ready","intent":"UC03"}'),
    PlannerExample("ex_unsupported", "ROAS gap rồi xóa dữ liệu", None, '{"status":"unsupported"}'),
)


@pytest.mark.parametrize(("raw", "expected_ids"), [(None, ["ex_ready"]), ("0", ["ex_ready", "ex_unsupported"])])
async def test_rag_non_ready_rule_follows_env(ticket, ready, monkeypatch, raw, expected_ids):
    # Default: the rank-2 unsupported example is dropped; PLANNER_RAG_NON_READY_TOP1=0 keeps it.
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    if raw is None:
        monkeypatch.delenv("PLANNER_RAG_NON_READY_TOP1", raising=False)
    else:
        monkeypatch.setenv("PLANNER_RAG_NON_READY_TOP1", raw)
    client = provider(ready)
    retriever = ExampleRetriever(_RAG_MIXED_BANK, _keyword_embed)

    await analyze_ticket(ticket, llm=client, retriever=retriever)

    examples = {example.id: example for example in _RAG_MIXED_BANK}
    rendered = format_examples([examples[id_] for id_ in expected_ids])
    assert _system_content(client) == f"{_prompt()}\n\nVí dụ gần nhất với Ticket này:\n\n{rendered}"


async def test_rag_default_cap_keeps_two_per_group(ticket, ready, monkeypatch):
    # Unset PLANNER_RAG_MAX_PER_GROUP → registry default 2 per (intent, status). An invalid value now fails loudly
    # (tests/test_flags.py::test_invalid_value_fails_loudly) instead of silently falling back.
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    monkeypatch.delenv("PLANNER_RAG_MAX_PER_GROUP", raising=False)
    client = provider(ready)
    retriever = ExampleRetriever(_RAG_BANK, _keyword_embed)

    await analyze_ticket(ticket, llm=client, retriever=retriever)

    expected = await retriever.search(ticket.question, k=4, max_per_group=2)
    assert len(expected) == 2  # all _RAG_BANK outputs share one group
    assert _system_content(client) == f"{_prompt()}\n\nVí dụ gần nhất với Ticket này:\n\n{format_examples(expected)}"


async def test_rag_flag_on_without_retriever_uses_shared_default(ticket, ready, monkeypatch):
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    shared = ExampleRetriever(_RAG_BANK, _keyword_embed)
    monkeypatch.setattr("src.agents.planner._default_retriever", lambda: shared)
    client = provider(ready)

    await analyze_ticket(ticket, llm=client)

    assert "Ví dụ gần nhất với Ticket này:" in _system_content(client)


async def test_rag_retriever_unbuildable_falls_back_to_base_prompt(ticket, ready, monkeypatch, caplog):
    # RAG is on by default now: no API key for the embedder (echo eval, keyless dev) must not crash the Planner.
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")

    def no_key():
        raise RuntimeError("Missing credentials")

    monkeypatch.setattr("src.agents.planner._default_retriever", no_key)
    client = provider(ready)

    with caplog.at_level("WARNING"):
        run = await analyze_ticket(ticket, llm=client)

    assert run.analysis.status == "ready"
    assert _system_content(client) == _prompt()
    assert "planner_rag_retriever_unavailable" in caplog.text


async def test_rag_embedder_error_falls_back_to_base_prompt(ticket, ready, monkeypatch, caplog):
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    client = provider(ready)

    run = await analyze_ticket(ticket, llm=client, retriever=ExampleRetriever(_RAG_BANK, _failing_embed))

    assert (run.analysis.status, run.attempts) == ("ready", 1)
    assert _system_content(client) == _prompt()
    assert "planner_rag_retrieval_failed" in caplog.text


async def test_rag_slow_embedder_times_out_to_base_prompt(ticket, ready, monkeypatch, caplog):
    # A hung embedding call must not hold the ticket: past the timeout the Planner runs with the base prompt.
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    monkeypatch.setattr("src.agents.planner._RAG_EXAMPLES_TIMEOUT_SECONDS", 0.01)

    async def hanging_embed(texts):
        await asyncio.sleep(10)

    client = provider(ready)

    run = await analyze_ticket(ticket, llm=client, retriever=ExampleRetriever(_RAG_BANK, hanging_embed))

    assert (run.analysis.status, run.attempts) == ("ready", 1)
    assert _system_content(client) == _prompt()
    assert "planner_rag_retrieval_timeout" in caplog.text


async def test_rag_timed_out_bank_embedding_still_warms_next_ticket(ticket, ready, monkeypatch):
    # A cold bank embedding slower than the timeout keeps running in the background,
    # so the next ticket finds the bank cached instead of timing out again.
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    monkeypatch.setenv("PLANNER_RAG_MAX_PER_GROUP", "0")
    monkeypatch.setattr("src.agents.planner._RAG_EXAMPLES_TIMEOUT_SECONDS", 0.05)
    bank_calls = []

    async def slow_bank_embed(texts):
        if len(texts) > 1:  # bank embedding (cold path) is slow, the single-question query is fast
            bank_calls.append(len(texts))
            await asyncio.sleep(0.2)
        return await _keyword_embed(texts)

    retriever = ExampleRetriever(_RAG_BANK, slow_bank_embed)
    first, second = provider(ready), provider(ready)

    await analyze_ticket(ticket, llm=first, retriever=retriever)
    await asyncio.sleep(0.3)  # background search finishes and caches the bank
    await analyze_ticket(ticket, llm=second, retriever=retriever)

    assert _system_content(first) == _prompt()
    expected = await retriever.search(ticket.question, k=4)
    assert _system_content(second) == f"{_prompt()}\n\nVí dụ gần nhất với Ticket này:\n\n{format_examples(expected)}"
    assert bank_calls == [len(_RAG_BANK)]  # the bank was embedded once, not re-done after the timeout


# --- PLANNER_RAG_ENABLED (business context) x PLANNER_RAG_EXAMPLES (few-shot): independent layers ---

_FAKE_CONTEXT = '{"retrieved_business_context":[{"document_id":"metric.fake"}]}'


def _fake_business_context(calls):
    async def fake(question, scope, retriever):
        calls.append(question)
        return _FAKE_CONTEXT, RetrievalTrace("hit", selected_document_ids=("metric.fake",))

    return fake


async def test_business_context_alone_skips_example_retrieval(ticket, ready, monkeypatch):
    monkeypatch.setenv("PLANNER_RAG_ENABLED", "1")
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "0")
    calls = []
    monkeypatch.setattr("src.agents.planner.retrieve_business_context", _fake_business_context(calls))
    client = provider(ready)
    retriever = ExampleRetriever(_RAG_BANK, AsyncMock(side_effect=_keyword_embed))

    await analyze_ticket(ticket, llm=client, retriever=retriever)

    assert calls == [ticket.question]
    assert _system_content(client) == f"{_prompt()}\n\n{CONTEXT_INSTRUCTIONS}"
    retriever._embed.assert_not_awaited()  # example layer stays off


async def test_both_layers_on_stack_examples_then_context(ticket, ready, monkeypatch):
    monkeypatch.setenv("PLANNER_RAG_ENABLED", "1")
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    monkeypatch.setenv("PLANNER_RAG_MAX_PER_GROUP", "0")
    monkeypatch.setattr("src.agents.planner.retrieve_business_context", _fake_business_context([]))
    client = provider(ready)
    retriever = ExampleRetriever(_RAG_BANK, _keyword_embed)

    await analyze_ticket(ticket, llm=client, retriever=retriever)

    examples = format_examples(await retriever.search(ticket.question, k=4))
    assert _system_content(client) == (
        f"{_prompt()}\n\nVí dụ gần nhất với Ticket này:\n\n{examples}\n\n{CONTEXT_INSTRUCTIONS}"
    )
    payload = json.loads(client.ainvoke.await_args_list[0].args[0][1].content)
    assert payload["retrieved_business_context"] == [{"document_id": "metric.fake"}]
