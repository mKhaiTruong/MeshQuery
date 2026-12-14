"""Planner "LLM extracts, code decides": overrule an LLM ask-back when its own slots are complete.

The LLM is good at reading the ticket (slots) but too cautious at judging whether they are enough
(HO1 K02 K04 K36: metric + period read right, still ``needs_clarification``). Here code takes the
verdict: if the LLM's slots pass the full READY validation, the ticket is READY. Any check that
fails (missing period, bare "ROAS", no threshold, ...) keeps the LLM's ask-back.

On by default (live @5bc5be7: HO1 97 -> 98/106, K02 K04 K36 up; AR12 107/107). ``PLANNER_CODE_DECIDES=0`` turns it off.
"""

import logging
from os import getenv

from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.planner_guards.roas_gap_threshold import _has_roas_gap_evidence
from src.agents.planner_models import PlannerAnalysis, PlannerTicket
from src.agents.planner_validation import _validate_analysis
from src.agents.query_registry import PlannerIntent
from src.models.schemas import PlannerStatus

logger = logging.getLogger(__name__)

# Thêm vào system prompt khi bật cờ: LLM hỏi lại vẫn phải trả slot đã đọc được để code phán.
SLOT_INSTRUCTION = (
    "Khi trả needs_clarification, vẫn điền intent, domains, metrics, filters, metric_scope, ranking "
    "và threshold mà Ticket đã xác định được; không bỏ trống chỉ vì muốn hỏi lại. "
    "Hệ thống sẽ tự kiểm tra lại các trường này bằng quy tắc nghiệp vụ."
)


def code_decides_enabled() -> bool:
    """Return True unless ``PLANNER_CODE_DECIDES=0``."""
    return getenv("PLANNER_CODE_DECIDES", "1").strip() != "0"


ROAS_PAIR = frozenset({"reported_roas", "reconciled_roas"})


def _is_two_roas_one_period(analysis: PlannerAnalysis, question: str) -> bool:
    """Return whether a compare_period reading is really UC03: both ROAS, no base period, gap wording."""
    filters = analysis.filters
    return (
        analysis.intent == PlannerIntent.COMPARE_PERIOD
        and set(analysis.metrics) == ROAS_PAIR
        and filters is not None and filters.compare_start is None and filters.compare_end is None
        and _has_roas_gap_evidence(question)
    )


def without_slots(analysis: PlannerAnalysis) -> PlannerAnalysis | None:
    """Return an ask-back stripped of its slots (the pre-flag shape), or None when it is not an ask-back."""
    if analysis.status != PlannerStatus.NEEDS_CLARIFICATION:
        return None
    logger.info("planner_code_decides_drop_slots")
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=analysis.suggestions)


def overrule_clarification(
    raw: PlannerAnalysis,
    validated: PlannerAnalysis,
    ticket: PlannerTicket,
    knowledge_scope: RetrievalScope | None,
) -> PlannerAnalysis | None:
    """Return a READY analysis when the LLM asked back but its slots pass READY validation, else None.

    Only the LLM's own ask-back is overruled: when code produced the clarification (different
    chips), code already found a real gap and keeps it.

    Example: "roas ds < 1 t10 năm 2026" → LLM: needs_clarification + filter_metric, reconciled_roas,
    2026-10 → READY. "roas t10 năm 2026" → bare ROAS check fails → None (keep the ask-back).
    """
    if raw.status != PlannerStatus.NEEDS_CLARIFICATION or validated.status != PlannerStatus.NEEDS_CLARIFICATION:
        return None
    if validated.suggestions != raw.suggestions:
        return None
    if raw.intent is None or not raw.metrics or raw.filters is None or raw.filters.period_start is None:
        return None
    candidate = raw.model_copy(update={"status": PlannerStatus.READY, "suggestions": []})
    if _is_two_roas_one_period(candidate, ticket.question):
        # "compare 2 loại roas … t10.2026" (HO1 K04): LLM thấy "compare" → compare_period rồi hỏi kỳ đối chiếu.
        # Cả 2 ROAS + 1 kỳ + câu nêu 2 loại ROAS = UC03 theo định nghĩa nghiệp vụ.
        candidate = candidate.model_copy(update={"intent": PlannerIntent.ROAS_GAP})
    try:
        decided = _validate_analysis(candidate, ticket, knowledge_scope=knowledge_scope)
    except ValueError as exc:
        logger.info("planner_code_decides_keep reason=%s", exc)
        return None
    if decided.status != PlannerStatus.READY:
        logger.info("planner_code_decides_keep reason=%s", decided.status)
        return None
    logger.info("planner_code_decides_ready intent=%s metrics=%s", decided.intent, ",".join(decided.metrics))
    return decided
