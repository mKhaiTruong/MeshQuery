"""Pre-LLM guard registry: order, first answer wins, channel-without-data defers."""

from src.agents.planner_guards import PRE_LLM_GUARDS, Guard, run_pre_llm_guards
from src.agents.planner_models import PlannerAnalysis
from src.models.schemas import PlannerStatus

ASK = PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=["x"])
NO = PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)


def test_registry_names_are_unique():
    names = [guard.name for guard in PRE_LLM_GUARDS]
    assert len(names) == len(set(names))


def test_first_answer_wins():
    guards = (Guard("none", lambda q, s: None), Guard("ask", lambda q, s: ASK), Guard("no", lambda q, s: NO))
    assert run_pre_llm_guards("bất kỳ", guards=guards) is ASK


def test_channel_without_data_skips_deferring_guards():
    guards = (Guard("ask", lambda q, s: ASK, defer_to_channel_check=True), Guard("no", lambda q, s: NO))
    assert run_pre_llm_guards("chi phí kênh Zalo tháng 10/2026", guards=guards) is NO
    assert run_pre_llm_guards("chi phí kênh Google tháng 10/2026", guards=guards) is ASK


def test_no_guard_answers_a_plain_question():
    assert run_pre_llm_guards("chi phí quảng cáo tháng 10/2026") is None
