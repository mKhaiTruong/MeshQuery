"""Planner guard: campaign filter by a money threshold with no period at all → ask the period (HO1 K59)."""

import logging
import re

from src.agents.capability_parameters import MONEY_UNITS, THRESHOLD
from src.agents.planner_guards.lexicon import word_pattern
from src.agents.planner_models import PlannerAnalysis, PlannerTicket
from src.agents.planner_patterns import _strip_accents
from src.agents.planner_periods import _period_chips
from src.agents.query_registry import METRIC_REGISTRY
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")

# "các chiến dịch mà chi phí trên 5 triệu" là lọc chiến dịch (trong phạm vi) nhưng thiếu kỳ: gpt-4o-mini hay trả
# unsupported thay vì hỏi kỳ (HO1 K59, K61). Chỉ chạy khi câu KHÔNG có dấu hiệu kỳ nào (kể cả tương đối:
# "tháng trước", "gần đây", "t9", "q3", "2026") — có dấu hiệu thì để LLM / luồng kỳ cũ xử lý.
_CAMPAIGN = word_pattern("campaign_subject")  # catalog/guard_lexicon.yaml
_PERIOD_CUE = word_pattern("period_cue")
_PERIOD_TOKEN = re.compile(r"(?<!\w)(?:[tq]\d{1,2}|w\d{1,2}|(?:19|20)\d{2}|\d{1,2}/\d{1,4})(?!\w)", re.IGNORECASE)


def threshold_missing_period_issue(question: str) -> "PlannerAnalysis | None":
    """Ask the period, with month chips, for a money-threshold campaign filter that names no period.

    Skipped once a clarification line was sent (the LLM then reads the whole thread).
    """
    if "\n" in question:
        return None
    folded = _strip_accents(question).casefold()
    if not _CAMPAIGN.search(folded):
        return None
    if not any(match["unit"] in MONEY_UNITS for match in THRESHOLD.finditer(question.casefold())):
        return None
    if _PERIOD_CUE.search(folded) or _PERIOD_TOKEN.search(folded):
        return None
    domains = {str(domain) for metric in METRIC_REGISTRY.values() for domain in metric.domains}
    chips = _period_chips(PlannerTicket(question=question), domains)
    if not chips:
        return None
    logger.info("planner_threshold_missing_period")
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips)
