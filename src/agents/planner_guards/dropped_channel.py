"""Planner guard: the Manager retyped the whole question and left its channel out: on purpose, or just answering? → ask."""

import logging

from src.agents.planner_models import PlannerAnalysis
from src.agents.whole_question import dropped_channel_buttons
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")


def dropped_channel_issue(question: str) -> "PlannerAnalysis | None":
    """ "roas ds t11 trừ email" → "ROAS đối soát tháng 11/2026": Chỉ lấy Email · Không tính Email · Tất cả kênh."""
    buttons = dropped_channel_buttons(question)
    if not buttons:
        return None
    logger.info("planner_dropped_channel")
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=buttons)
