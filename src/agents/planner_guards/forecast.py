"""Planner: forecast (split from planner.py; planner re-exports)."""

import logging
import re

from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import _strip_accents
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")


# Dự báo / dự đoán tương lai: app chỉ đọc số đã có (AR12 N61, N62, N69, N72, N77). Chạy trên bản bỏ dấu.
_FORECAST = re.compile(r"(?<!\w)(?:du\s+(?:doan|bao)|forecast(?:ing)?|predict(?:ion)?s?|projection)(?!\w)", re.IGNORECASE)


def forecast_issue(question: str) -> "PlannerAnalysis | None":
    """Refuse a forecast ("dự báo chi phí tháng 12", "du doan ca thang", "forecast doanh thu")."""
    if not _FORECAST.search(_strip_accents(question.split("\n", 1)[0])):
        return None
    logger.info("planner_forecast")
    return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
