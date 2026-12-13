"""Planner: forecast (split from planner.py, which re-exports it)."""

import logging

from src.agents.planner_guards.lexicon import word_pattern
from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import _strip_accents
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")


# Dự báo / dự đoán tương lai: app chỉ đọc số đã có (AR12 N61, N62, N69, N72, N77). Chạy trên bản bỏ dấu.
_FORECAST = word_pattern("forecast")  # catalog/guard_lexicon.yaml


def forecast_issue(question: str) -> "PlannerAnalysis | None":
    """Refuse a forecast ("dự báo chi phí tháng 12", "du doan ca thang", "forecast doanh thu")."""
    if not _FORECAST.search(_strip_accents(question.split("\n", 1)[0])):
        return None
    logger.info("planner_forecast")
    return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
