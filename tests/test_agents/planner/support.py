"""Helper dùng chung cho test Planner: provider giả + nhận diện hỏi lại kênh."""

import json
from unittest.mock import AsyncMock, Mock

from langchain_core.messages import AIMessage

from src.agents import planner
from src.agents.planner import _CHANNEL_SCOPE_SUGGESTION, PlannerTicket, _parse_channel_chip, analyze_ticket


def provider(*outputs):
    return Mock(
        ainvoke=AsyncMock(
            side_effect=[AIMessage(content=value if isinstance(value, str) else json.dumps(value)) for value in outputs]
        )
    )


def is_channel_ask_back(suggestions):
    """Return whether the ask-back is channel chips that read back, or the fallback when no catalog channel (#127)."""
    if suggestions == [_CHANNEL_SCOPE_SUGGESTION]:
        return True
    return bool(suggestions) and all(_parse_channel_chip(chip) is not None for chip in suggestions)


def metric_output(intent, metric, domains, **filters):
    return {"status": "ready", "intent": intent, "domains": domains, "metrics": [metric], "filters": filters}


LLM_ASKS_PERIOD = {"status": "needs_clarification", "suggestions": ["Cung cấp kỳ chính, kèm năm."]}


def llm_asks(metric: str | None = None, intent: str = "query_metric") -> dict:
    """Return a classifier output that asks back, optionally with the metric it already read."""
    if metric is None:
        return {"status": "needs_clarification", "suggestions": ["Xác nhận một chỉ số thực tế cần lấy trong kỳ."]}
    domains = sorted(planner.METRIC_REGISTRY[metric].domains)
    return {**LLM_ASKS_PERIOD, "intent": intent, "metrics": [metric], "domains": domains}


PROPOSAL_QUESTION = "Tổng chi phí quảng cáo tháng 11/2026, email với tiktok thì khỏi tính"
PROPOSAL_OUTPUT = {
    "status": "ready", "intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
    "filters": {"period_start": "2026-11-01", "period_end": "2026-12-01", "channels": None,
                "exclude_channels": ["email", "tiktok"]},
    "suggestions": [],
}
VERIFIER_MATCH = {"verdict": "match", "metric": "ad_spend", "quote": "chi phí quảng cáo"}


PARTIAL_MONTH_ASK_BACK = "App đang tính theo tháng — bạn muốn xem cả tháng chứa khoảng ngày này không?"


def channel_run(question, metric, domains, channels, quote, **filters):
    """Run the Planner with an LLM that picks query_metric + `channels`; the verifier agrees."""
    client = provider(
        metric_output("query_metric", metric, domains, channels=channels, **filters),
        {"verdict": "match", "metric": metric, "quote": quote},
    )
    return analyze_ticket(PlannerTicket(question=question), llm=client)
