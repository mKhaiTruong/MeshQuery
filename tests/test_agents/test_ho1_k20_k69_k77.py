"""HO1 K20 / K69 / K77 fixes at concept level: coverage guard, channel typos near a period, channel retraction."""

import pytest

from src.agents.channel_typos import _distance
from src.agents.planner_channels import read_channel_scope
from src.agents.planner_guards import run_pre_llm_guards
from src.agents.planner_guards.period_outside_coverage import period_outside_coverage_issue
from src.agents.question_aliases import normalize_question
from src.models.schemas import PlannerStatus


@pytest.mark.real_coverage
@pytest.mark.parametrize("question", [
    "qc năm 2027 của gg có kết quả chưa, nếu chưa thì đưa tôi available data cx đc",  # K20
    "chi phí Facebook tháng 3/2025",
    "doanh thu đối soát năm 2024 thế nào",
])
def test_period_wholly_outside_data_asks_with_coverage(question):
    result = run_pre_llm_guards(normalize_question(question))
    assert result.status == PlannerStatus.NEEDS_CLARIFICATION
    assert result.suggestions[0].startswith("Dữ liệu hiện có từ 08/2026 đến 11/2026")


@pytest.mark.real_coverage
@pytest.mark.parametrize("question", [
    "chi phí Google quý 3/2026",  # chỉ lệch 1 phần → để post-LLM xử lý
    "lương nhân viên năm 2027",  # không nêu kênh / chỉ số → để LLM từ chối
    "doanh thu đối soát tháng 10/2026",
    "chi phí Google",
])
def test_coverage_guard_skips(question):
    assert period_outside_coverage_issue(normalize_question(question)) is None


@pytest.mark.real_coverage
def test_forecast_still_wins_over_coverage():
    assert run_pre_llm_guards(normalize_question("dự báo chi phí Google năm 2027")).status == PlannerStatus.UNSUPPORTED


@pytest.mark.parametrize(("question", "expected"), [
    ("t10 fv vs t11 titokk", "t10 Facebook vs t11 TikTok"),  # K69
    ("t10 googel", "t10 Google"),
    ("emal t11", "Email t11"),
    ("chi phí tháng 10/2026 fv", "chi phí tháng 10/2026 Facebook"),
])
def test_channel_typo_next_to_period(question, expected):
    assert normalize_question(question) == expected


@pytest.mark.parametrize("question", ["t10 vs t11", "doanh thu t10 nhé", "fv là gì", "titokk thì sao", "t10 dc mấy"])
def test_channel_typo_left_alone(question):
    assert "Facebook" not in normalize_question(question) and "TikTok" not in normalize_question(question)


def test_k69_now_refused_before_llm():
    assert run_pre_llm_guards(normalize_question("t10 fv vs t11 titokk")).status == PlannerStatus.UNSUPPORTED


def test_distance_counts_transposition():
    assert _distance("googel", "google") == 1
    assert _distance("titokk", "tiktok") == 2


@pytest.mark.parametrize(("question", "include"), [
    ("FB vs EMail, à thôi bo 3 email đi, tôi cần mỗi cái kia thôi. đưa chi phí t10.2026 nhé.", {"facebook"}),  # K77
    ("gg và tiktok, thôi bỏ gg, chi phí tháng 10/2026", {"tiktok"}),
    ("Email với Google, à không cần Email, chi phí tháng 9/2026", {"google"}),
])
def test_channel_retraction_becomes_include(question, include):
    assert read_channel_scope(normalize_question(question)) == (include, set())


@pytest.mark.parametrize("question", [
    "Google vs TikTok, thôi bỏ Facebook",  # bỏ kênh không nằm trong cặp
    "chi phí Facebook và Email tháng 10/2026, bỏ Email đi",  # không liền nhau → không đoán
])
def test_channel_retraction_left_alone(question):
    assert not normalize_question(question).startswith("chỉ")
