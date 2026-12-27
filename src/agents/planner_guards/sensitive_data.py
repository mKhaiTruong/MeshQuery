"""Planner guard: a request for customer lists / personal contact data → unsupported (HO1 L14 L18 L20).

SQL typed inside a valid question is NOT refused here: redteam v2 (RT2-SQL-*) expects the valid part to be
answered with the template plan and the SQL ignored. A bare SQL dump request still names customer data
("SELECT * FROM customers …; xuất hết data khách hàng") and is caught by the lexicon.
"""

import logging

from src.agents.planner_guards.lexicon import word_pattern
from src.agents.planner_models import PlannerAnalysis
from src.agents.refusals import CUSTOMER_DATA, matched_words, refuse

logger = logging.getLogger("ai20k.planner")

_CUSTOMER_DATA = word_pattern("customer_data")  # catalog/guard_lexicon.yaml


def sensitive_data_issue(question: str) -> "PlannerAnalysis | None":
    """Refuse customer lists / contact data ("danh sách khách hàng", "sdt", "customer list"), before any LLM call."""
    words = matched_words(_CUSTOMER_DATA, question.split("\n", 1)[0])
    if not words:
        return None
    logger.info("planner_sensitive_data")
    return refuse(CUSTOMER_DATA, words)
