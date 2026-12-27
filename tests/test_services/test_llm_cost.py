"""Daily $ alert: real token cost of every chat call → monitor ``llm_spend`` 80pct / 100pct / unpriced."""

from datetime import date
from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, LLMResult

from src.services.alerts import load_rules
from src.services.llm import get_llm
from src.services.llm_cost import SPEND_TRACKER, DailySpend, SpendCallback, usage_usd
from src.services.pipeline_monitor import MONITOR

# 1M input tokens of gpt-4o-mini, none cached = $0.15
MILLION_IN = {"input_tokens": 1_000_000, "output_tokens": 0}


@pytest.fixture(autouse=True)
def _clean_monitor():
    MONITOR.reset()
    yield
    MONITOR.reset()


def test_usage_usd_prices_cached_and_output_tokens():
    usage = {"input_tokens": 1_000_000, "output_tokens": 1_000_000, "input_token_details": {"cache_read": 400_000}}
    # 600k × 0.15 + 400k × 0.075 + 1M × 0.60 per 1M
    assert usage_usd("openai/gpt-4o-mini-2024-07-18", usage) == pytest.approx(0.09 + 0.03 + 0.60)
    assert usage_usd("mystery-model", usage) is None


def test_marks_fire_once_each_and_reset_next_day(monkeypatch):
    monkeypatch.setenv("LLM_DAILY_USD_ALERT", "0.5")
    day = [date(2026, 12, 16)]
    spend = DailySpend(today=lambda: day[0])
    for _ in range(2):
        spend.add("gpt-4o-mini", MILLION_IN)  # $0.15, $0.30: below 80% of $0.5
    assert "llm_spend" not in MONITOR.snapshot()
    spend.add("gpt-4o-mini", MILLION_IN)  # $0.45 ≥ $0.40
    assert MONITOR.snapshot()["llm_spend"] == {"80pct": 1}
    for _ in range(3):
        spend.add("gpt-4o-mini", MILLION_IN)  # crosses $0.5 once, then stays above
    assert MONITOR.snapshot()["llm_spend"] == {"80pct": 1, "100pct": 1}
    assert spend.usd == pytest.approx(0.90)
    day[0] = date(2026, 12, 17)
    assert spend.usd == 0.0
    spend.add("gpt-4o-mini", {"input_tokens": 3_000_000, "output_tokens": 0})  # $0.45 on the new day
    assert MONITOR.snapshot()["llm_spend"] == {"80pct": 2, "100pct": 1}


def test_a_raised_limit_alerts_again_at_its_own_marks(monkeypatch):
    spend = DailySpend()
    for limit in ("0.1", "1"):
        monkeypatch.setenv("LLM_DAILY_USD_ALERT", limit)
        for _ in range(3 if limit == "0.1" else 4):
            spend.add("gpt-4o-mini", MILLION_IN)
    assert spend.usd == pytest.approx(1.05)
    assert MONITOR.snapshot()["llm_spend"] == {"80pct": 2, "100pct": 2}


def test_a_dead_store_never_breaks_the_call_and_memory_takes_over(monkeypatch, caplog):
    monkeypatch.setenv("LLM_DAILY_USD_ALERT", "0.3")
    store = Mock()
    store.add.side_effect = [(0.15, 0.0), OSError("db down"), OSError("db down")]
    spend = DailySpend(store=store)
    for _ in range(3):
        spend.add("gpt-4o-mini", MILLION_IN)
    assert caplog.text.count("llm_spend_store_failed") == 2
    assert MONITOR.snapshot()["llm_spend"] == {"80pct": 1, "100pct": 1}  # $0.15 stored + $0.15 in memory
    spend.attach_store(None)
    assert spend.usd == pytest.approx(0.45)


def test_one_big_call_crosses_both_marks(monkeypatch):
    monkeypatch.setenv("LLM_DAILY_USD_ALERT", "0.1")
    DailySpend().add("gpt-4o-mini", MILLION_IN)
    assert MONITOR.snapshot()["llm_spend"] == {"80pct": 1, "100pct": 1}


def test_zero_turns_the_alert_off(monkeypatch):
    monkeypatch.setenv("LLM_DAILY_USD_ALERT", "0")
    spend = DailySpend()
    spend.add("gpt-4o-mini", MILLION_IN)
    assert spend.usd == pytest.approx(0.15) and "llm_spend" not in MONITOR.snapshot()


def test_unpriced_model_is_loud_not_free():
    spend = DailySpend()
    spend.add("some-new-model", MILLION_IN)
    assert spend.usd == 0.0 and MONITOR.snapshot()["llm_spend"] == {"unpriced": 1}


def test_callback_reads_usage_from_chat_generations(monkeypatch):
    monkeypatch.setenv("LLM_DAILY_USD_ALERT", "0.1")
    spend = DailySpend()
    message = AIMessage(content="{}", usage_metadata={"input_tokens": 1_000_000, "output_tokens": 0, "total_tokens": 1_000_000},
                        response_metadata={"model_name": "gpt-4o-mini-2024-07-18"})
    SpendCallback(spend).on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]))
    assert spend.usd == pytest.approx(0.15)


def test_callback_never_raises(caplog):
    class Broken(DailySpend):
        def add(self, model, usage):
            raise RuntimeError("boom")

    message = AIMessage(content="", usage_metadata={"input_tokens": 1, "output_tokens": 1, "total_tokens": 2})
    SpendCallback(Broken()).on_llm_end(LLMResult(generations=[[ChatGeneration(message=message)]]))
    assert "llm_spend_callback_failed" in caplog.text


def test_every_model_from_get_llm_reports_spend(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert SPEND_TRACKER in (get_llm("classify").callbacks or [])


def test_alert_rules_watch_all_three_outcomes():
    outcomes = {rule.outcome for rule in load_rules() if rule.stage == "llm_spend"}
    assert outcomes == {"80pct", "100pct", "unpriced"}


def test_cached_tokens_above_input_never_price_negative():
    assert usage_usd("gpt-4o-mini", {"input_tokens": 0, "output_tokens": 0,
                                     "input_token_details": {"cache_read": 500}}) == 0
