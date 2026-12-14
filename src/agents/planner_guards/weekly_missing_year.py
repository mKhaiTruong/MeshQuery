"""Planner guard: week-by-week inside a month named without a year → ask the year (HO1 K37, K39)."""

import logging
import re

from src.agents.planner_models import PlannerAnalysis, PlannerTicket
from src.agents.planner_patterns import _strip_accents
from src.agents.planner_periods import _period_chips, ticket_periods
from src.agents.query_registry import METRIC_REGISTRY
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")

# "chi phí Facebook từng tuần trong t11 để xem xu hướng": trend theo tuần (trong phạm vi) nhưng thiếu năm.
# gpt-4o-mini trả unsupported, verifier đọc "trend 3–12 months" nên giữ từ chối (sửa prompt verifier ❌: K20 rớt).
# Code hỏi năm luôn, chip = tháng đó ở các năm có dữ liệu. Có năm / khoảng ngày → để luồng cũ xử lý.
_WEEKLY = re.compile(r"(?<!\w)(?:tung|moi|theo|cac|hang)\s+tuan(?!\w)|(?<!\w)weekly(?!\w)", re.IGNORECASE)


def weekly_missing_year_issue(question: str) -> "PlannerAnalysis | None":
    """Ask the year, with month chips, for a weekly breakdown of a month written without a year.

    Example: "chi phí Facebook từng tuần trong tháng 11" → ``["Tháng 11/2026", "Tháng 11/2025"]``
    (newest covered first). Skipped after a clarification line, or when a full period is named.
    """
    if "\n" in question or not _WEEKLY.search(_strip_accents(question)):
        return None
    ticket = PlannerTicket(question=question)
    try:
        periods, partial, date_range, _ = ticket_periods(ticket, comparing=False)
    except (ValueError, OverflowError):
        return None
    if periods or date_range or not any(kind == "tháng" for kind, _ in partial):
        return None
    domains = {str(domain) for metric in METRIC_REGISTRY.values() for domain in metric.domains}
    chips = _period_chips(ticket, domains)
    if not chips:
        return None
    logger.info("planner_weekly_missing_year")
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips)
