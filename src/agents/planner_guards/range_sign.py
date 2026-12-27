"""Planner guard: "t9 - t10", "t9 > t10" with no word that says how to read the sign → from … to …, or one against the other?"""

import logging

from src.agents.planner_models import PlannerAnalysis
from src.agents.range_signs import range_sign_buttons
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")


def range_sign_issue(question: str) -> "PlannerAnalysis | None":
    """Ask with two buttons: "chi phí t9 > t10/2026" → Từ tháng 9 đến tháng 10/2026 · So sánh tháng 9 với tháng 10/2026."""
    buttons = range_sign_buttons(question)
    if not buttons:
        return None
    logger.info("planner_range_sign")
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=buttons)
