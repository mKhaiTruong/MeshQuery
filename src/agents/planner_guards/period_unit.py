"""Planner guard: "3/2026" with no unit word anywhere → ask month, week or quarter (GitHub issue #3)."""

import logging

from src.agents.bare_periods import bare_period_chips
from src.agents.planner_models import PlannerAnalysis
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")


def period_unit_issue(question: str) -> "PlannerAnalysis | None":
    """Ask with one chip per possible unit: "chi phí 3/2026" → Tháng 3/2026 · Tuần 3/2026 · Quý 3/2026.

    Chips outside the data are offered too: they say what the Manager may mean, the coverage rule answers next.
    """
    chips = bare_period_chips(question)
    if not chips:
        return None
    logger.info("planner_period_unit")
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips)
