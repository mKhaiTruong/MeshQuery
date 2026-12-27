"""Every ask-back should have something to click: turn the LLM's own prose question into buttons.

Live (2026-12-27, AR12 + HO1 + weeks): 63 of 239 ask-backs were a long sentence written by the LLM ("Vui lòng xác nhận năm
của tháng 9 và tháng 10…") with nothing to press. Code reads what is missing itself, one thing at a time: metric, then period
(or only its year), base period, ranking, and offers values the data holds. A button that was already pressed is never asked again.
The coverage note and the trend range hint keep their sentence and get buttons under it. Other prompts written by code rules stay
as they are: they name a real conflict. When code cannot tell what is missing (a threshold, "mấy tháng gần đây") the LLM's sentence stays.
"""

import logging
import re

from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.capability_parameters import ranking_buttons
from src.agents.capability_registry import CAPABILITY_REGISTRY
from src.agents.channel_split import channel_ranking, per_channel
from src.agents.planner_metrics import (
    _METRIC_HINTS,
    _PUBLIC_AMBIGUOUS_METRIC_TERMS,
    _literal_metric_label,
    _metric_chips,
    _metric_clarification,
    _metric_label_matches,
    _metric_text,
    _metric_vocabulary,
)
from src.agents.planner_models import PlannerAnalysis, PlannerTicket
from src.agents.planner_patterns import COMPARE_WORDS, PERIOD_TOKEN
from src.agents.planner_periods import _covered_months, _period_chips, relative_chips, ticket_periods
from src.agents.query_registry import METRIC_REGISTRY, PlannerIntent
from src.agents.question_aliases import normalize_question
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")

# Câu nhắc, không phải câu trả lời bấm được. Cùng luật với `isPrompt` ở web/lib/ask-back.ts (test canh 2 bản giống nhau).
PROMPT_STARTS = (
    "bạn|xin|hãy|vui lòng|cung cấp|cho biết|ghi rõ|làm rõ|nêu|xác nhận|xác định|chọn|thu hẹp|dữ liệu hiện có"
)
_PROMPT = re.compile(rf"\?\s*$|^(?:{PROMPT_STARTS}) ", re.IGNORECASE)
_COVERAGE_NOTE = "Dữ liệu hiện có từ "
_RANGE_HINT = "Ghi rõ khoảng từ 3 đến 12 "  # planner_periods.trend_range_hint
_RANGE_EXAMPLE = re.compile(r", ví dụ (tuần \d+/\d+ đến tuần \d+/\d+)\.$")
# Câu nhắc do code viết mà code cũng tự tìm được giá trị để bấm (planner_validation.py).
_ANSWERABLE = (
    "Xác nhận lại các mốc thời gian và năm cần phân tích.", "Cung cấp kỳ chính, kèm năm.", "Cung cấp kỳ đối chiếu, kèm năm.",
    "Ghi rõ số chiến dịch từ 1 đến 100 và xếp theo giá trị cao nhất hay thấp nhất.",
)
_COMPARING = re.compile(rf"(?<!\w)(?:{COMPARE_WORDS})(?!\w)", re.IGNORECASE)
# Câu không gọi tên chỉ số nhưng nói chuyện tốn tiền ("ngốn", "đốt") → chi phí. Không có dấu vết nào thì LLM chỉ đoán.
_SPENDING = re.compile(r"(?<!\w)(?:chi|cp|ngốn|ngon|tốn|ton|đốt|dot|tiêu|tieu|xài|xai|spend|spent|spending|cost)(?!\w)", re.IGNORECASE)
_YEAR = re.compile(r"(?<!\d)20\d\d(?!\d)")
_EVERY_DOMAIN = {str(domain) for metric in METRIC_REGISTRY.values() for domain in metric.domains}
_WEEK = re.compile(r"(?<!\w)(?:tuần|tuan|week)(?!\w)", re.IGNORECASE)


def is_prompt(suggestion: str) -> bool:
    """True for "Vui lòng cung cấp kỳ…", False for a value the Manager can send as is ("Tháng 10/2026")."""
    return bool(_PROMPT.search(suggestion.strip()))


def with_buttons(
    result: PlannerAnalysis, ticket: PlannerTicket, knowledge_scope: RetrievalScope | None = None, raw: PlannerAnalysis | None = None,
) -> PlannerAnalysis:
    """Return ``result`` with clickable answers when it is an ask-back that has none, else ``result`` itself.

    Args:
        result: Validated analysis, or the answer of a pre-LLM guard.
        ticket: Normalized ticket; later lines are earlier answers.
        knowledge_scope: Caller's Knowledge scope: a metric outside it is never offered.
        raw: The LLM's answer behind ``result``. Its prose question is replaced only when it is the LLM's own.
    """
    if result.status != PlannerStatus.NEEDS_CLARIFICATION or result.proposed is not None:
        return result
    asked_before = _already_pressed(result.suggestions, ticket)
    if not asked_before and any(not is_prompt(suggestion) for suggestion in result.suggestions):
        return result
    first = result.suggestions[0] if result.suggestions else ""
    try:
        if first.startswith(_COVERAGE_NOTE):
            trend = raw is not None and raw.intent == PlannerIntent.TREND_ANALYSIS  # 1 tháng không vẽ được xu hướng
            buttons, kept = _every_covered_month() if trend else _covered_month_buttons(ticket), result.suggestions
        elif first.startswith(_RANGE_HINT):
            buttons, kept = _range_buttons(first), result.suggestions
        elif raw is not None and (asked_before or result.suggestions == raw.suggestions or set(result.suggestions) <= set(_ANSWERABLE)):
            buttons, kept = _missing_value_buttons(ticket, raw, knowledge_scope, asked_before), []
        else:
            return result
    except (ValueError, OverflowError):  # kỳ gõ ngược / không đọc được: giữ câu hỏi cũ
        return result
    if not buttons:
        return result
    logger.info("planner_ask_back_buttons count=%s", len(buttons))
    return result.model_copy(update={"suggestions": [*kept, *buttons]})


def _already_pressed(suggestions: list[str], ticket: PlannerTicket) -> str | None:
    """The button among ``suggestions`` that an earlier answer line already holds: asking it again is a loop (HO1 K32)."""
    answers = {_metric_text(line) for line in ticket.question.split("\n")[1:]}
    return next((chip for chip in suggestions if not is_prompt(chip) and _metric_text(normalize_question(chip)) in answers), None)


def _range_buttons(hint: str) -> list[str]:
    """A range the app can draw a trend for: the example in the week hint, or every month in the data."""
    if example := _RANGE_EXAMPLE.search(hint):
        return [example[1][0].upper() + example[1][1:]]
    return _every_covered_month() if "tháng" in hint else []


def _every_covered_month() -> list[str]:
    """ "Tháng 8/2026 đến tháng 11/2026" when the data is long enough for a trend."""
    months = _covered_months(_EVERY_DOMAIN)
    if not 3 <= len(months) <= 12:
        return []
    return [f"Tháng {months[-1].month}/{months[-1].year} đến tháng {months[0].month}/{months[0].year}"]


def _covered_month_buttons(ticket: PlannerTicket) -> list[str]:
    """Months to pick instead of the one the data does not hold. Two named periods: which one to replace is unknown → none."""
    if len(list(PERIOD_TOKEN.finditer(ticket.question))) != 1:
        return []
    return [f"Tháng {month.month}/{month.year}" for month in _covered_months(_EVERY_DOMAIN)[:3]]


def _missing_value_buttons(
    ticket: PlannerTicket, raw: PlannerAnalysis, scope: RetrievalScope | None, pressed: str | None = None,
) -> list[str]:
    """Buttons for the first thing still missing: metric → period → base period → ranking. ``pressed``: metric already answered."""
    vocabulary = _metric_vocabulary(scope)
    question = _metric_text(ticket.question)
    metrics = _metric_label_matches(_metric_text(pressed) if pressed else question, vocabulary)[0]
    if not metrics and raw.metrics and all(has_trace(name, question) for name in raw.metrics):
        metrics = set(raw.metrics)  # "roas: bc cao, ds thấp", "ngốn nhất": không đủ tên, nhưng câu có dấu vết của đúng loại LLM đọc
    if not metrics and pressed is None:
        families = {
            term for term in set(vocabulary.ambiguous) | _PUBLIC_AMBIGUOUS_METRIC_TERMS if re.search(_literal_metric_label(term), question)
        }
        if families:
            asked = _metric_clarification(families, vocabulary, PlannerIntent.QUERY_METRIC).suggestions
            return [chip for chip in asked if not is_prompt(chip)]
        accepts = CAPABILITY_REGISTRY[PlannerIntent.QUERY_METRIC].accepts_metrics
        return _metric_chips([name for name in METRIC_REGISTRY if accepts([name])], vocabulary)
    if not metrics or not metrics <= set(vocabulary.display_names):
        return []  # ngoài Knowledge scope của người hỏi: không gợi ý gì về nó
    domains = {str(domain) for name in metrics for domain in METRIC_REGISTRY[name].domains}
    buttons = _missing_period_buttons(ticket, raw, domains)
    if buttons is None:
        return []
    return buttons or _base_period_buttons(ticket, raw, domains) or (
        [] if raw.intent != PlannerIntent.RANK_METRIC
        else [chip for chip in ("Cao nhất", "Thấp nhất") if channel_ranking(f"{ticket.question}\n{chip}")] if per_channel(ticket.question)
        else ranking_buttons(ticket.question)
    )


def has_trace(metric: str, question: str) -> bool:
    """Whether the question holds a word of this metric's kind, so the LLM read it rather than guessed it."""
    pattern = _SPENDING if metric == "ad_spend" else _METRIC_HINTS.get(metric)
    return pattern is not None and bool(pattern.search(question))


def spending_without_period(ticket: PlannerTicket, metrics: list[str], question: str) -> bool:
    """ "tháng trước TikTok tiêu bao nhiêu tiền": the metric is clear without its name, so only the period is asked.

    With a period the question lacks something else (HO1 K76 "Fb ngốn hơn tiktok… tình hình 10/2026"): it keeps the metric buttons.
    """
    if metrics != ["ad_spend"] or not has_trace("ad_spend", question):
        return False
    try:
        periods, _, date_range, _ = ticket_periods(ticket, comparing=False)
    except (ValueError, OverflowError):
        return False
    return not periods and not date_range


def _missing_period_buttons(ticket: PlannerTicket, raw: PlannerAnalysis, domains: set[str]) -> list[str] | None:
    """Months to press, ``[]`` when the period is known, None when code cannot tell what period is meant."""
    periods, partial, date_range, _ = ticket_periods(ticket, comparing=False)
    if periods or date_range:
        return []
    if not partial and (chips := relative_chips(ticket.question, _covered_months(domains))):
        return chips
    if _WEEK.search(ticket.question) or any(kind != "tháng" for kind, _ in partial):
        return None
    if not partial:
        # "thangs 9/2026", "mấy tháng gần đây của năm 2026": đã nói kỳ mà code không đọc được, đừng hỏi như chưa nói
        return None if _YEAR.search(ticket.question) else _period_chips(ticket, domains)
    covered = _covered_months(domains)
    named = [[month for month in covered if month.month == number] for number in dict.fromkeys(number for _, number in partial)]
    if any(len(years) != 1 for years in named):
        return None  # không có dữ liệu, hoặc có ở 2 năm: không đoán
    months = [f"tháng {month.month}/{month.year}" for [month] in named]
    each = [f"T{text[1:]}" for text in months]
    if len(months) != 2:
        return each[:3]
    both = f"{each[0]} và {months[1]}"  # "t9 vs t10": chỉ thiếu năm
    if raw.intent == PlannerIntent.COMPARE_PERIOD or _COMPARING.search(ticket.question):
        return [both]
    return each if raw.intent == PlannerIntent.RANK_METRIC else [both, *each]


def _base_period_buttons(ticket: PlannerTicket, raw: PlannerAnalysis, domains: set[str]) -> list[str]:
    """ "So với tháng 10/2026": a comparison naming one whole month gets the two months before it (or after, for the first one)."""
    periods, partial, date_range, _ = ticket_periods(ticket, comparing=False)
    if raw.intent != PlannerIntent.COMPARE_PERIOD or len(periods) != 1 or partial or date_range:
        return []
    covered = _covered_months(domains)  # mới nhất trước
    start, end = periods[0]
    if start not in covered or (end - start).days > 31:
        return []
    others = [month for month in covered if month < start] or [month for month in reversed(covered) if month > start]
    return [f"So với tháng {month.month}/{month.year}" for month in others[:2]]
