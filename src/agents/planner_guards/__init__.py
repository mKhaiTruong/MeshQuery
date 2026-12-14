"""Planner guards: deterministic rules that answer a ticket before any LLM call.

Each guard lives in its own module (one rule + its lexicon) and gets its own test file.
Add a rule: write ``check(question, scope) -> PlannerAnalysis | None`` in a new module, then
append it to ``PRE_LLM_GUARDS``. Order matters: the first guard that answers wins.
Write rules at concept level with paraphrase tests (memory ``eval-overfit-policy``).
"""

from collections.abc import Callable
from dataclasses import dataclass

from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.planner_channels import unavailable_channels
from src.agents.planner_guards.arithmetic import arithmetic_adjustment_issue
from src.agents.planner_guards.forecast import forecast_issue
from src.agents.planner_guards.money_m_unit import money_m_unit_issue
from src.agents.planner_guards.roas_gap_threshold import roas_gap_absolute_threshold_issue
from src.agents.planner_guards.sensitive_data import sensitive_data_issue
from src.agents.planner_guards.split_period_channel import split_period_channel_issue
from src.agents.planner_guards.threshold_missing_period import threshold_missing_period_issue
from src.agents.planner_guards.vague_criterion import vague_criterion_issue
from src.agents.planner_guards.weekly_missing_year import weekly_missing_year_issue
from src.agents.planner_models import PlannerAnalysis


@dataclass(frozen=True)
class Guard:
    """One pre-LLM rule.

    ``defer_to_channel_check``: skip when the question names a channel without data, so the
    later "Chưa có dữ liệu kênh …" refusal is shown instead of this rule's ask-back.
    """

    name: str
    check: Callable[[str, RetrievalScope | None], PlannerAnalysis | None]
    defer_to_channel_check: bool = False


PRE_LLM_GUARDS: tuple[Guard, ...] = (
    Guard("sensitive_data", lambda q, _s: sensitive_data_issue(q)),  # SQL / danh sách khách hàng → unsupported
    # "t10 fb vs t11 tiktok": 2 kỳ khác kênh, contract không biểu diễn được → unsupported (HO1 K66–K68).
    Guard("split_period_channel", lambda q, _s: split_period_channel_issue(q), True),
    # UC03 + ngưỡng ROAS tuyệt đối → hỏi lại (trước đây LLM lờ điều kiện hoặc sai schema 3 lần → 502).
    Guard("roas_gap_absolute_threshold", lambda q, _s: roas_gap_absolute_threshold_issue(q), True),
    Guard("arithmetic_adjustment", lambda q, _s: arithmetic_adjustment_issue(q)),  # "trừ đi 20 triệu" → unsupported
    Guard("forecast", lambda q, _s: forecast_issue(q)),  # "dự báo …" → unsupported
    Guard("money_m_unit", lambda q, _s: money_m_unit_issue(q)),  # "trên 5m" → hỏi "5m là 5 triệu?"
    # "chiến dịch chi phí trên 5 triệu" không có kỳ → hỏi kỳ (mini hay từ chối, HO1 K59 K61).
    Guard("threshold_missing_period", lambda q, _s: threshold_missing_period_issue(q), True),
    Guard("vague_criterion", vague_criterion_issue, True),
    # "chi phí FB từng tuần trong t11" thiếu năm → hỏi năm (mini + verifier hay từ chối, HO1 K37 K39).
    Guard("weekly_missing_year", lambda q, _s: weekly_missing_year_issue(q), True),  # "đáng chú ý" không kèm chỉ số → hỏi chỉ số
)


def run_pre_llm_guards(
    question: str, scope: RetrievalScope | None = None, guards: tuple[Guard, ...] = PRE_LLM_GUARDS,
) -> PlannerAnalysis | None:
    """Return the first guard's answer for the normalized ``question``, or None to call the LLM."""
    unavailable = None
    for guard in guards:
        if guard.defer_to_channel_check:
            if unavailable is None:
                unavailable = bool(unavailable_channels(question))
            if unavailable:
                continue
        if (issue := guard.check(question, scope)) is not None:
            return issue
    return None
