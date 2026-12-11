"""One optional, budgeted classify call; failures fall back without failing the report."""

import asyncio
import json
import logging
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from pydantic import BaseModel, ConfigDict, Field

from src.models.schemas import ChartChoice, ChartIntent, EvidenceBundle
from src.services.chart_rules import allowed_charts, check_choice, default_chart
from src.services.llm import get_llm, llm_budget

logger = logging.getLogger("ai20k.charts")


class ChartSelector(Protocol):
    async def select(self, question: str, evidence: EvidenceBundle) -> ChartChoice | None: ...


class _Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    chart_id: str = Field(min_length=1, max_length=120)
    intent: ChartIntent


@lru_cache(maxsize=1)
def _prompt() -> str:
    return (Path(__file__).resolve().parents[2] / "prompts" / "chart_selection.md").read_text(encoding="utf-8")


class LlmChartSelector:
    def __init__(
        self, llm: Runnable | None = None, *, enabled: bool = False, stub: bool = False, timeout_seconds: float = 10,
    ) -> None:
        self._llm = llm
        self._enabled = enabled and not stub
        self._timeout = timeout_seconds

    async def select(self, question: str, evidence: EvidenceBundle) -> ChartChoice | None:
        if not self._enabled:
            return None
        charts = allowed_charts(evidence)
        if not charts:
            return None
        intent = None
        try:
            messages = [SystemMessage(content=_prompt()), HumanMessage(content=json.dumps({
                "question": question,
                "allowed": [chart.prompt_metadata() for chart in charts],
            }, ensure_ascii=False))]
            # No SDK retry or second interpretation: at most one provider call for a new draft.
            llm = self._llm if self._llm is not None else get_llm("classify", max_retries=0)
            async with asyncio.timeout(self._timeout):
                llm_budget.consume()
                response = await llm.ainvoke(messages)
            selected = _Selection.model_validate_json(response.content)
            intent = selected.intent
            chart = check_choice(selected.chart_id, charts)
            if chart is not None:
                return ChartChoice(id=chart.id, kind=chart.kind, intent=intent, source="llm")
            logger.info("chart fallback reason=not_allowed")
        except Exception:
            # Provider messages may contain prompts or credentials. Never log exception text or user input.
            logger.info("chart fallback reason=unavailable_or_invalid")
        chart = default_chart(charts, intent)
        return ChartChoice(
            id=chart.id, kind=chart.kind, intent=intent or chart.intents[0], source="fallback",
        ) if chart is not None else None
