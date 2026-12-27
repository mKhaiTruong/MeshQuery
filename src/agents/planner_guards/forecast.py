"""Planner: forecast (split from planner.py, which re-exports it)."""

import logging

from src.agents.planner_guards.lexicon import word_pattern
from src.agents.planner_models import PlannerAnalysis
from src.agents.refusals import FORECAST, matched_words, refuse

logger = logging.getLogger("ai20k.planner")


# Dự báo / dự đoán tương lai: app chỉ đọc số đã có (AR12 N61, N62, N69, N72, N77). Chạy trên bản bỏ dấu.
_FORECAST = word_pattern("forecast")  # catalog/guard_lexicon.yaml


def forecast_issue(question: str) -> "PlannerAnalysis | None":
    """Refuse a forecast ("dự báo chi phí tháng 12", "du doan ca thang", "forecast doanh thu")."""
    words = matched_words(_FORECAST, question.split("\n", 1)[0])
    if not words:
        return None
    logger.info("planner_forecast")
    return refuse(FORECAST, words)
