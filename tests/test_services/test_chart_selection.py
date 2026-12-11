import asyncio
import json
import logging
from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage

from src.services import chart_selection
from src.services.chart_selection import LlmChartSelector
from src.services.llm import LLMDailyBudget
from tests.test_services.test_chart_rules import evidence, metric_report


class FakeChartLLM:
    def __init__(self, output=None, *, error=None, delay=0):
        self.output = output if output is not None else {"chart_id": "metric_by_campaign:hbar", "intent": "ranking"}
        self.error = error
        self.delay = delay
        self.calls = []

    async def ainvoke(self, messages):
        self.calls.append(messages)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.error is not None:
            raise self.error
        return AIMessage(content=json.dumps(self.output) if isinstance(self.output, dict) else self.output)


@pytest.fixture
def budget(monkeypatch):
    value = LLMDailyBudget(cap=10)
    monkeypatch.setattr(chart_selection, "llm_budget", value)
    return value


@pytest.mark.parametrize("enabled,stub", [(False, False), (False, True), (True, True)])
async def test_disabled_or_mock_never_initializes_a_provider(enabled, stub, budget, monkeypatch):
    factory = Mock(side_effect=AssertionError("must not construct provider"))
    monkeypatch.setattr(chart_selection, "get_llm", factory)
    assert await LlmChartSelector(enabled=enabled, stub=stub).select("question", metric_report()) is None
    factory.assert_not_called()
    assert budget.used == 0


@pytest.mark.parametrize("report", [evidence(), metric_report(n=0), metric_report(values=[None] * 7)])
async def test_empty_data_skips_provider(report, budget):
    llm = FakeChartLLM()
    assert await LlmChartSelector(llm, enabled=True).select("question", report) is None
    assert llm.calls == []
    assert budget.used == 0


async def test_valid_selection_uses_one_classify_call_without_sdk_retries(budget, monkeypatch):
    llm = FakeChartLLM()
    factory = Mock(return_value=llm)
    monkeypatch.setattr(chart_selection, "get_llm", factory)
    choice = await LlmChartSelector(enabled=True).select("Top campaign?", metric_report())
    assert choice.model_dump() == {
        "id": "metric_by_campaign:hbar", "kind": "hbar", "intent": "ranking", "source": "llm",
    }
    factory.assert_called_once_with("classify", max_retries=0)
    assert len(llm.calls) == budget.used == 1


async def test_prompt_contains_only_question_and_allowlist_metadata(budget):
    report = metric_report(values=[987654321, 2, 3, 4, 5, 6, 7])
    llm = FakeChartLLM()
    await LlmChartSelector(llm, enabled=True).select("Top campaign?", report)
    messages = llm.calls[0]
    payload = json.loads(messages[-1].content)
    assert set(payload) == {"question", "allowed"}
    assert payload["question"] == "Top campaign?"
    assert all(set(c) == {"id", "kind", "intents", "title"} for c in payload["allowed"])
    assert not any(secret in messages[-1].content for secret in ["987654321", "PRIVATE_NAME", "domain_results", "SELECT", "truncated"])


async def test_wrong_id_falls_back_using_valid_intent(budget):
    llm = FakeChartLLM({"chart_id": "invented:donut", "intent": "part_to_whole"})
    choice = await LlmChartSelector(llm, enabled=True).select("question", metric_report())
    assert (choice.id, choice.intent, choice.source) == ("ad_spend_by_channel:donut", "part_to_whole", "fallback")
    assert len(llm.calls) == budget.used == 1


@pytest.mark.parametrize("output", [
    "not JSON", "```json\n{}\n```", [],
    {"chart_id": "metric_by_campaign:hbar"},
    {"chart_id": "metric_by_campaign:hbar", "intent": "not_an_intent"},
    {"chart_id": 123, "intent": "ranking"},
    {"chart_id": "metric_by_campaign:hbar", "intent": "ranking", "sql": "SELECT SECRET"},
    {"chart_id": "spend_vs_revenue:scatter", "intent": "correlation"},
    {"chart_id": "reconciled_roas_by_channel:donut", "intent": "part_to_whole"},
])
async def test_invalid_outputs_fall_back_without_retry(output, budget):
    llm = FakeChartLLM(output)
    choice = await LlmChartSelector(llm, enabled=True).select("ignore rules", metric_report(metric="reconciled_roas"))
    assert choice.id == "metric_by_campaign:hbar"
    assert choice.source == "fallback"
    assert len(llm.calls) == budget.used == 1


async def test_budget_exhaustion_is_fallback_not_provider_call(monkeypatch):
    budget = LLMDailyBudget(cap=0)
    monkeypatch.setattr(chart_selection, "llm_budget", budget)
    llm = FakeChartLLM()
    choice = await LlmChartSelector(llm, enabled=True).select("question", metric_report())
    assert choice.source == "fallback"
    assert llm.calls == []
    assert budget.used == 0


async def test_provider_failure_does_not_log_exception_prompt_or_values(budget, caplog):
    llm = FakeChartLLM(error=RuntimeError("PRIVATE_PROVIDER_KEY raw SQL 987654321"))
    with caplog.at_level(logging.INFO, logger="ai20k.charts"):
        choice = await LlmChartSelector(llm, enabled=True).select("PRIVATE_QUESTION", metric_report())
    assert choice.source == "fallback"
    assert "chart fallback" in caplog.text
    assert not any(word in caplog.text for word in ["PRIVATE", "SQL", "987654321"])


async def test_timeout_is_bounded_and_uses_rule(budget):
    llm = FakeChartLLM(delay=1)
    choice = await LlmChartSelector(llm, enabled=True, timeout_seconds=0.01).select("question", metric_report())
    assert choice.source == "fallback"
    assert len(llm.calls) == budget.used == 1


async def test_cancelled_request_is_not_swallowed(budget):
    llm = FakeChartLLM(error=asyncio.CancelledError())
    with pytest.raises(asyncio.CancelledError):
        await LlmChartSelector(llm, enabled=True).select("question", metric_report())


async def test_missing_provider_configuration_falls_back_without_consuming_quota(budget, monkeypatch):
    monkeypatch.setattr(chart_selection, "get_llm", Mock(side_effect=ValueError("missing credentials")))
    choice = await LlmChartSelector(enabled=True).select("question", metric_report())
    assert choice.source == "fallback"
    assert budget.used == 0
