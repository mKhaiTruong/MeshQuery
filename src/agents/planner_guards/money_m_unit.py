"""Planner guard: "5m" / "2.5M" as a money amount → ask back whether it means million (HO1 K59 review)."""

import logging
import re

from src.agents.planner_models import PlannerAnalysis
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")

# Số + "m"/"M" đứng riêng ("trên 5m", "2.5 M"): thường là triệu nhưng "m" nhiều nghĩa (mét, phút, million / mille)
# → hỏi lại thay vì đoán (Khuê 2026-12-14). "củ" / "mil" chắc chắn hơn nên đổi thẳng ở catalog/aliases.yaml.
_M_AMOUNT = re.compile(r"(?<![\w.,/])(?P<number>\d+(?:[.,]\d+)?)\s*m(?![\w/])", re.IGNORECASE)
M_UNIT_CHIP = "Đúng, {number}m là {number} triệu"


def money_m_unit_issue(question: str) -> "PlannerAnalysis | None":
    """Ask "Ý bạn là 5 triệu?" for an amount written with a bare m/M. Skipped once a clarification line was sent."""
    if "\n" in question:
        return None
    match = _M_AMOUNT.search(question)
    if match is None:
        return None
    logger.info("planner_money_m_unit")
    return PlannerAnalysis(
        status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=[M_UNIT_CHIP.format(number=match["number"])],
    )
