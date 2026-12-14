"""Planner: arithmetic (split from planner.py, which re-exports it)."""

import logging
import re

from src.agents.capability_parameters import MONEY_UNITS
from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import _strip_accents
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")


# Phép cộng / trừ một số tiền lên kết quả ("trừ đi 20 triệu", "cộng thêm 5%"): ngoài capability (AR12 N83, N86).
# Cần số + đơn vị tiền / %, nên "trừ Email", "tru kenh gg" (loại kênh) không khớp. Chạy trên bản bỏ dấu.
_ARITHMETIC_ADJUSTMENT = re.compile(
    r"(?<!\w)(?:tru|bot|khau\s+tru|cong)(?:\s+(?:di|them|ra))?\s+\d+(?:[.,]\d+)?\s*"
    rf"(?:{_strip_accents('|'.join(MONEY_UNITS))}|ti|d|%)(?!\w)",
    re.IGNORECASE,
)


def arithmetic_adjustment_issue(question: str) -> "PlannerAnalysis | None":
    """Refuse a question that adds / subtracts an amount from the result ("trừ đi 20 triệu ngân sách")."""
    first = question.split("\n", 1)[0]
    if not _ARITHMETIC_ADJUSTMENT.search(_strip_accents(first)):
        return None
    logger.info("planner_arithmetic_adjustment")
    return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
