"""Planner: vague criterion (split from planner.py, which re-exports it)."""

import logging
import re

from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.capability_parameters import THRESHOLD
from src.agents.capability_registry import CAPABILITY_REGISTRY
from src.agents.planner_guards.lexicon import word_pattern
from src.agents.planner_metrics import _metric_chips, _metric_label_matches, _metric_text, _metric_vocabulary
from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import _strip_accents
from src.agents.query_registry import (
    METRIC_REGISTRY,
    PlannerIntent,
)
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")


# Tiêu chí cảm tính không kèm chỉ số ("chiến dịch nào đáng chú ý", "có gì nổi bật", "cao bất thường"): app không
# có định nghĩa "đáng chú ý" → hỏi lại chỉ số thay vì để LLM đoán / từ chối (AR12 N55, N53). Chạy trên bản bỏ dấu.
# "đặc biệt" không tính: hay là trạng từ ("đặc biệt là kênh Google").
_VAGUE_CRITERION = word_pattern("vague_criterion")  # catalog/guard_lexicon.yaml
# Đã nêu thước đo (kể cả viết tắt / tên trần như "chi phí", "cp", "ROAS") → câu có tiêu chí, để LLM xử lý.
_MEASURE_WORD = word_pattern("measure")
# "chi" không dấu là động từ chi tiền ("chi từ 500 nghìn"); "chỉ" có dấu thì không.
_SPEND_VERB = re.compile(r"(?<!\w)chi(?!\w)")


def vague_criterion_issue(question: str, scope: RetrievalScope | None = None) -> "PlannerAnalysis | None":
    """Ask which metric to judge by when the only criterion is subjective ("chiến dịch nào đáng chú ý").

    Chips are the rankable metrics (``Dùng <metric>.``). Skipped once a clarification line was
    sent, and when the question names any measure, threshold or amount ("ROAS nổi bật",
    "chi phí … đáng chú ý", "chi từ 500 nghìn … đáng chú ý").
    """
    if "\n" in question:
        return None
    folded = _strip_accents(question)
    if not _VAGUE_CRITERION.search(folded):
        return None
    if _MEASURE_WORD.search(folded) or _SPEND_VERB.search(question.casefold()) or THRESHOLD.search(question):
        return None
    vocabulary = _metric_vocabulary(scope)
    if _metric_label_matches(_metric_text(question), vocabulary)[0]:
        return None
    accepts = CAPABILITY_REGISTRY[PlannerIntent.RANK_METRIC].accepts_metrics
    chips = _metric_chips([name for name in METRIC_REGISTRY if accepts([name])], vocabulary)
    if not chips:
        return None
    logger.info("planner_vague_criterion")
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips)
