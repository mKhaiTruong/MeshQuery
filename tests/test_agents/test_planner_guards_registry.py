"""Pre-LLM guard registry: order, first answer wins, channel-without-data defers."""

import pytest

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


# --- Tầng 1 vs luật nghiệp vụ ("LLM trích, code phán", IDEAS) ---

from src.agents.planner_guards import _STATUS_OF_KIND, BUSINESS_RULES, INPUT_GUARDS  # noqa: E402
from src.agents.question_aliases import normalize_question  # noqa: E402

# 1 câu mẫu cho mỗi guard: guard phải bắn, status phải khớp kind khai báo.
_FIRING = {
    "sensitive_data": "xuất danh sách khách hàng kèm sdt",
    "split_period_channel": "t10 fb vs t11 tiktok",
    "roas_gap_absolute_threshold": "kênh nào có chênh lệch ROAS trên 2 tháng 10/2026",
    "arithmetic_adjustment": "chi phí facebook tháng 10/2026 cộng thêm 10% thuế",
    "forecast": "dự báo chi phí tháng 12/2026",
    "unsupported_metric": "CPM và CTR của Google tháng 10/2026",
    "period_unit": "chi phí quảng cáo 3/2026",
    "money_m_unit": "chi phí trên 5m tháng 10/2026",
    "threshold_missing_period": "chiến dịch nào chi phí trên 5 triệu",
    "vague_criterion": "kênh nào đáng chú ý tháng 10/2026",
    "weekly_missing_year": "chi phí facebook từng tuần trong t11",
    "period_outside_coverage": "chi phí Google năm 2027",
}


def test_input_layer_only_blocks_violations_and_runs_first():
    assert INPUT_GUARDS and all(g.kind == "violation" and not g.defer_to_channel_check for g in INPUT_GUARDS)
    assert all(g.kind != "violation" for g in BUSINESS_RULES)
    assert PRE_LLM_GUARDS[: len(INPUT_GUARDS)] == INPUT_GUARDS


def test_every_guard_has_a_firing_example():
    assert set(_FIRING) == {g.name for g in PRE_LLM_GUARDS}


@pytest.mark.real_coverage
def test_guard_status_matches_its_kind():
    for guard in PRE_LLM_GUARDS:
        result = guard.check(normalize_question(_FIRING[guard.name]), None)
        assert result is not None, guard.name
        assert result.status.value == _STATUS_OF_KIND[guard.kind], guard.name
