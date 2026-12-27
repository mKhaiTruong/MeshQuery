"""Planner "LLM extracts, code decides": overrule an LLM ask-back when its own slots are complete.

The LLM is good at reading the ticket (slots) but too cautious at judging whether they are enough
(HO1 K02 K04 K36: metric + period read right, still ``needs_clarification``). Here code takes the
verdict: if the LLM's slots pass the full READY validation, the ticket is READY. Any check that
fails (missing period, bare "ROAS", no threshold, ...) keeps the LLM's ask-back.

On by default (live @5bc5be7: HO1 97 -> 98/106, K02 K04 K36 up; AR12 107/107). ``PLANNER_CODE_DECIDES=0`` turns it off.
"""

import logging
import re
from datetime import date

from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.ask_back_buttons import with_buttons
from src.agents.planner_guards.roas_gap_threshold import _has_roas_gap_evidence
from src.agents.planner_metrics import named_metrics
from src.agents.planner_models import PlannerAnalysis, PlannerTicket
from src.agents.planner_periods import _covered_months, _period_chips, relative_chips, ticket_periods
from src.agents.planner_validation import _relocate_misplaced_fields, _validate_analysis
from src.agents.query_registry import METRIC_REGISTRY, PlannerIntent
from src.flags import flag
from src.models.schemas import PlannerStatus
from src.services.tracing import node, traced

logger = logging.getLogger(__name__)

# Thêm vào system prompt khi bật cờ: LLM hỏi lại vẫn phải trả slot đã đọc được để code phán.
SLOT_INSTRUCTION = (
    "Khi trả needs_clarification, vẫn điền intent, domains, metrics, filters, metric_scope, ranking "
    "và threshold mà Ticket đã xác định được; không bỏ trống chỉ vì muốn hỏi lại. "
    "Hệ thống sẽ tự kiểm tra lại các trường này bằng quy tắc nghiệp vụ."
)


def code_decides_enabled() -> bool:
    """Return True unless flag ``code_decides`` is off (``PLANNER_CODE_DECIDES``, default on)."""
    return flag("code_decides")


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


@traced("planner.repair_slots", inputs=lambda raw, question: raw)
def repair_slots(raw: PlannerAnalysis, question: str) -> PlannerAnalysis:
    """Fix a known LLM slot mix-up before validation: both ROAS + one period read as compare_period → UC03.

    Live HO1 K08 (gpt-4.1-mini, 3/4 runs): "so ROAS báo cáo và ROAS đối soát t11" came back compare_period
    with both ROAS, which fails validation (``compare_period_invalid_metrics``) on every retry → 502-like
    PlannerError → the cascade fell back to the cheap ask-back. Same definition as K04 (``_is_two_roas_one_period``).
    """
    if _is_two_roas_one_period(raw, question):
        logger.info("planner_slot_repair compare_period->UC03")
        return raw.model_copy(update={"intent": PlannerIntent.ROAS_GAP})
    return raw


def without_slots(analysis: PlannerAnalysis) -> PlannerAnalysis | None:
    """Return an ask-back stripped of its slots (the pre-flag shape), or None when it is not an ask-back."""
    if analysis.status != PlannerStatus.NEEDS_CLARIFICATION:
        return None
    logger.info("planner_code_decides_drop_slots")
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=analysis.suggestions)


@traced("planner.overrule_clarification")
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


def _roas_pair_reading(raw: PlannerAnalysis, question: str) -> PlannerAnalysis:
    """Read a question naming both ROAS labels over one period as UC03, whatever the LLM picked (HO1 K08).

    Live: "so ROAS báo cáo và ROAS đối soát t11 …" came back ``compare_period`` + ``reported_roas`` only
    ("so" read as "so sánh 2 kỳ"). Both labels named + gap evidence + no base period = UC03 by definition
    (same rule as ``_is_two_roas_one_period``). Only used to build a proposal the Manager still confirms.
    """
    filters = raw.filters
    if (
        named_metrics(question) & ROAS_PAIR != ROAS_PAIR or not _has_roas_gap_evidence(question)
        or (filters is not None and filters.compare_start is not None)
    ):
        return raw
    return raw.model_copy(update={
        "intent": PlannerIntent.ROAS_GAP, "metrics": ["reported_roas", "reconciled_roas"],
        "domains": sorted({domain for metric in ROAS_PAIR for domain in METRIC_REGISTRY[metric].domains}),
    })


def missing_year_proposal(
    raw: PlannerAnalysis,
    validated: PlannerAnalysis,
    ticket: PlannerTicket,
    knowledge_scope: RetrievalScope | None,
) -> PlannerAnalysis | None:
    """Attach "Ý bạn là: … tháng 11/2026 …?" when the only gap is the year of one month (HO1 K08).

    "so ROAS báo cáo và ROAS đối soát t11 của các kênh, trừ tiktok": the LLM reads every slot but the
    year is missing. When the data holds that month in exactly one year, code re-validates the LLM's
    slots as if the Manager had clicked that month's chip ("Tháng 11/2026"); READY → the ask-back
    carries it as proposal (one click [Đúng]). Two covered years, a full period or a proposal already
    attached → None (keep the plain ask-back). Later turns count too: "doanh thu tháng 10 bao nhiêu" →
    chip "Dùng doanh thu đối soát." → "Ý bạn là: … tháng 10/2026?" instead of asking for the period again.
    """
    if (
        validated.status != PlannerStatus.NEEDS_CLARIFICATION or validated.proposed is not None
        or raw.intent is None or not raw.metrics or raw.filters is None
        or any(metric not in METRIC_REGISTRY for metric in raw.metrics)
    ):
        return None
    try:
        periods, partial, date_range, _ = ticket_periods(ticket, comparing=False)
    except (ValueError, OverflowError):
        return None
    if periods or date_range or len(set(partial)) != 1 or partial[0][0] != "tháng":
        return None
    month = partial[0][1]
    raw = _roas_pair_reading(raw, ticket.question)
    domains = {str(domain) for metric in raw.metrics for domain in METRIC_REGISTRY[metric].domains}
    years = [first.year for first in _covered_months(domains) if first.month == month]
    if len(years) != 1:
        return None
    start = date(years[0], month, 1)
    end = date(start.year + start.month // 12, start.month % 12 + 1, 1)
    filters = raw.filters.model_copy(update={"grain": raw.filters.grain or "month", "period_start": start, "period_end": end})
    candidate = raw.model_copy(update={"status": PlannerStatus.READY, "suggestions": [], "filters": filters})
    clicked = PlannerTicket(question=f"{ticket.question}\nTháng {month}/{years[0]}")
    try:
        decided = _validate_analysis(candidate, clicked, knowledge_scope=knowledge_scope)
    except ValueError as exc:
        logger.info("planner_year_proposal_dropped reason=%s", exc)
        return None
    if decided.status != PlannerStatus.READY:
        return None
    logger.info("planner_year_proposal intent=%s month=%s", decided.intent, start.isoformat())
    return validated.with_proposal(decided)


def missing_period_chips(
    raw: PlannerAnalysis,
    validated: PlannerAnalysis,
    ticket: PlannerTicket,
    knowledge_scope: RetrievalScope | None,
) -> PlannerAnalysis | None:
    """Swap the LLM's own "Vui lòng cung cấp kỳ…" for month chips when the period is the only gap.

    "campaign nào chi nhiều nhất?": the LLM reads rank_metric + ad_spend, only the period is missing. Code
    re-validates those slots as if the newest covered month had been picked; READY → nothing else is
    missing → chips "Tháng 11/2026", … (query_metric already gets them from ``_missing_slot_clarification``).
    A question that names any period or talks in weeks keeps the LLM's wording.
    """
    if (
        validated.status != PlannerStatus.NEEDS_CLARIFICATION or validated.proposed is not None
        or validated.suggestions != raw.suggestions or raw.intent is None or not raw.metrics
        or any(metric not in METRIC_REGISTRY for metric in raw.metrics)
    ):
        return None
    try:
        if any(ticket_periods(ticket, comparing=False)[:3]):
            return None
        domains = {str(domain) for metric in raw.metrics for domain in METRIC_REGISTRY[metric].domains}
        if re.search(r"\btuần\b", ticket.question, re.IGNORECASE) and not relative_chips(ticket.question, _covered_months(domains)):
            return None
        chips = _period_chips(ticket, domains)
        if not chips:
            return None
        clicked = PlannerTicket(question=f"{ticket.question}\n{chips[0]}")
        candidate = raw.model_copy(update={"status": PlannerStatus.READY, "suggestions": []})
        decided = _validate_analysis(candidate, clicked, knowledge_scope=knowledge_scope)
    except (ValueError, OverflowError):
        return None
    if decided.status != PlannerStatus.READY:
        return None
    logger.info("planner_period_chips intent=%s", decided.intent)
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips)


def read_answer(content: str, ticket: PlannerTicket, knowledge_scope: RetrievalScope | None) -> PlannerAnalysis:
    """Turn one raw Planner answer into the validated analysis for ``ticket``; ``ValueError`` when it does not hold."""
    with node("planner.decode", input=content) as step:
        result = _read_answer(content, ticket, knowledge_scope)
        step.output(result)
        return result


def _read_answer(content: str, ticket: PlannerTicket, knowledge_scope: RetrievalScope | None) -> PlannerAnalysis:
    code_decides = code_decides_enabled()
    raw = PlannerAnalysis.model_validate_json(_relocate_misplaced_fields(content))
    if code_decides:
        raw = repair_slots(raw, ticket.question)  # "2 ROAS + 1 kỳ" đọc nhầm compare_period → UC03 (K04, K08)
    try:
        result = _validate_analysis(raw, ticket, knowledge_scope=knowledge_scope)
    except ValueError:
        if not (code_decides and (raw := without_slots(raw)) is not None):
            raise
        # Slot của câu hỏi lại chỉ để code phán: slot hỏng (metric lạ, kênh không có trong câu…) → bỏ slot,
        # giữ câu hỏi lại như trước khi bật cờ, không biến thành 502 (live HO1 K84 K85).
        result = _validate_analysis(raw, ticket, knowledge_scope=knowledge_scope)
    if code_decides and (decided := overrule_clarification(raw, result, ticket, knowledge_scope)):
        return decided  # LLM trích slot, code phán: slot đủ → READY dù LLM hỏi lại
    if code_decides and (proposed := missing_year_proposal(raw, result, ticket, knowledge_scope)):
        return proposed  # chỉ thiếu năm, data có đúng 1 năm → "Ý bạn là: … tháng 11/2026?" (HO1 K08)
    if code_decides and (chips := missing_period_chips(raw, result, ticket, knowledge_scope)):
        return chips  # chỉ thiếu kỳ → chip tháng thay câu "Vui lòng cung cấp kỳ…" của LLM
    return with_buttons(result, ticket, knowledge_scope, raw) if code_decides else result
