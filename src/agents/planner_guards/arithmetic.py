"""Planner guard: an added / subtracted amount that ``split_manager_amount`` could not take out of the question."""

import logging

from src.agents.manager_amount import ADJUSTMENT, fold
from src.agents.planner_models import PlannerAnalysis
from src.agents.refusals import AMOUNT, cut, refuse

logger = logging.getLogger("ai20k.planner")


def arithmetic_adjustment_issue(question: str) -> "PlannerAnalysis | None":
    """Refuse a calculation the report cannot show ("cộng thêm 10% thuế", "trừ 10 triệu của Facebook khỏi tháng 9").

    The simple form ("trừ đi 20 triệu dự phòng" from one total) never gets here: the Planner has already taken the amount
    out of the question, see ``src/agents/manager_amount.py``. Without this rule the LLM drops the calculation silently.
    """
    line = question.split("\n", 1)[0]
    hits = [cut(line, *hit.span()) for hit in ADJUSTMENT.finditer(fold(line))]
    if not hits:
        return None
    logger.info("planner_arithmetic_adjustment")
    return refuse(AMOUNT, hits)
