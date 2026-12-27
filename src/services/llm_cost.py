"""Real $ of every chat LLM call: one price table (eval + app) and a daily spend alert.

``SPEND_TRACKER`` is attached as a LangChain callback to every model ``get_llm`` builds. Each finished call
adds ``usage_metadata`` x ``PRICES`` to today's total (Vietnam day); crossing 80% / 100% of flag
``llm_daily_usd_alert`` records monitor stage ``llm_spend`` once each, which ``catalog/alerts.yaml`` turns into
Discord alerts. An unpriced model records ``unpriced`` (fail loud: its spend is unknown, not zero).

It only warns; blocking stays with ``LLM_DAILY_CAP``. In-memory per process (restart → 0), embeddings not counted.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from datetime import date, datetime, timedelta, timezone
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from src.flags import flag

logger = logging.getLogger("ai20k.llm_spend")

# USD per 1M tokens (input, cached input, output), https://openai.com/api/pricing (2026-12-13).
# Keyed by model prefix: the API reports dated names such as "gpt-4o-mini-2024-07-18". Longest prefix wins.
PRICES: dict[str, tuple[float, float, float]] = {
    "gpt-4o-mini": (0.15, 0.075, 0.60),
    "gpt-4o": (2.50, 1.25, 10.00),
    "gpt-4.1-mini": (0.40, 0.10, 1.60),
    "gpt-4.1": (2.00, 0.50, 8.00),
    "typesafe/jev-1.16": (0.021, 0.021, 0.0),  # https://openrouter.ai/typesafe/jev-1.16 (2026-12-27)
}
_VN = timezone(timedelta(hours=7))


def price_of(model: str) -> tuple[float, float, float] | None:
    """Price row for ``model`` (OpenRouter's ``openai/`` prefix ignored), or None when unpriced."""
    model = model.removeprefix("openai/")
    match = max((k for k in PRICES if model.startswith(k)), key=len, default=None)
    return PRICES.get(match)


def usage_usd(model: str, usage: Mapping[str, Any]) -> float | None:
    """USD of one ``usage_metadata`` dict; None when the model has no price."""
    price = price_of(model)
    if price is None:
        return None
    inp, out = usage.get("input_tokens", 0) or 0, usage.get("output_tokens", 0) or 0
    cached = min((usage.get("input_token_details") or {}).get("cache_read", 0) or 0, inp)  # never negative $
    return ((inp - cached) * price[0] + cached * price[1] + out * price[2]) / 1e6


def _vn_today() -> date:
    return datetime.now(_VN).date()


class DailySpend:
    """Today's chat-LLM $ for this process; records ``llm_spend`` 80pct / 100pct once per day."""

    def __init__(self, today: Callable[[], date] = _vn_today) -> None:
        self._today = today
        self._lock = threading.Lock()
        self._day = today()
        self._usd = 0.0
        self._fired: set[str] = set()

    @property
    def usd(self) -> float:
        with self._lock:
            self._roll_day()
            return self._usd

    def _roll_day(self) -> None:
        today = self._today()
        if today != self._day:
            self._day, self._usd, self._fired = today, 0.0, set()

    def add(self, model: str, usage: Mapping[str, Any]) -> None:
        from src.services.pipeline_monitor import MONITOR  # late import: monitor → alerts → flags at startup

        cost = usage_usd(model, usage)
        if cost is None:
            MONITOR.record("llm_spend", "unpriced")
            logger.warning("llm_spend_unpriced model=%s", model)
            return
        limit = float(flag("llm_daily_usd_alert"))
        with self._lock:
            self._roll_day()
            self._usd += cost
            total = self._usd
            crossed = [] if limit <= 0 else [
                mark for mark, share in (("80pct", 0.8), ("100pct", 1.0))
                if total >= limit * share and mark not in self._fired
            ]
            self._fired.update(crossed)
        for mark in crossed:
            MONITOR.record("llm_spend", mark)
            logger.warning("llm_spend_%s usd=%.4f limit=%.2f", mark, total, limit)

    def reset(self) -> None:
        with self._lock:
            self._day, self._usd, self._fired = self._today(), 0.0, set()


class SpendCallback(BaseCallbackHandler):
    """LangChain callback: feed each finished chat call's token usage into ``DailySpend``."""

    def __init__(self, spend: DailySpend) -> None:
        self.spend = spend

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        try:
            for generations in response.generations:
                for generation in generations:
                    message = getattr(generation, "message", None)
                    usage = getattr(message, "usage_metadata", None)
                    if usage:
                        model = (message.response_metadata or {}).get("model_name") or "unknown"
                        self.spend.add(model, usage)
        except Exception:  # noqa: BLE001 — spend tracking must never break an LLM call
            logger.exception("llm_spend_callback_failed")


DAILY_SPEND = DailySpend()
SPEND_TRACKER = SpendCallback(DAILY_SPEND)
