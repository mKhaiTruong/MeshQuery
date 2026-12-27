"""Gõ tay câu trả lời đúng ý 1 nút vừa đưa = bấm nút đó (src/agents/typed_answers.py)."""

from pathlib import Path

import pytest
import yaml

from src.agents.query_registry import METRIC_REGISTRY
from src.agents.typed_answers import _SHORT_NAMES, as_button, as_pressed, says_yes
from src.models.schemas import ClarificationAnswer, Error

CASES = yaml.safe_load((Path(__file__).parents[2] / "poc/2026-12-27-typed-answers/answers.yaml").read_text(encoding="utf-8"))["cases"]
ROAS = ["Dùng ROAS đối soát.", "Dùng ROAS báo cáo."]
ONE_MONTH = ["Tháng 10/2026"]


@pytest.mark.parametrize("case", CASES, ids=[f"{case['a']}|{case['buttons'][0]}" for case in CASES])
def test_the_answers_written_before_the_code(case):
    want = case["want"]["rewrite"] if isinstance(case["want"], dict) else case["want"]
    assert as_button(case["a"], case["buttons"]) == (want or case["a"])


@pytest.mark.parametrize(("typed", "buttons"), [
    ("đừng đối soát", ROAS),  # bỏ dấu trùng "dùng"
    ("dung doi soat", ROAS),
    ("báo cáo cho tôi", ROAS),  # bảo app báo cáo, không phải chọn ROAS báo cáo
    ("thật", ROAS),
    ("doanh thu đối soát", ROAS),  # chỉ số khác họ với 2 nút
    ("tháng này", [*ONE_MONTH, "Tuần 10/2026"]),
    ("7 thang thap nhat", ["5 chiến dịch cao nhất"]),  # "7 thằng" hay "7 tháng"?
    ("đừng", ONE_MONTH),
])
def test_words_that_mean_something_else_are_left_alone(typed, buttons):
    assert as_button(typed, buttons) == typed


def test_a_button_that_names_two_metrics_is_never_picked_by_one_of_them():
    assert as_button("đối soát", ["Dùng ROAS đối soát và ROAS báo cáo."]) == "đối soát"


def test_every_metric_the_app_can_offer_has_a_short_name():
    """Thêm chỉ số mà quên chữ ngắn thì gõ tay lại bị hỏi lặp."""
    assert set(_SHORT_NAMES) == set(METRIC_REGISTRY)


def test_a_real_button_and_a_prompt_come_back_as_they_are():
    assert as_button(ROAS[1], ROAS) == ROAS[1]
    assert as_button("ok", ["Vui lòng cung cấp kỳ cần phân tích."]) == "ok"


def test_yes_confirms_a_proposal_and_only_then():
    asked = Error(code="needs_clarification", message="Ý bạn là: chi phí tháng 10/2026?", suggestions=["Tháng 10/2026", "Tháng 9/2026"])
    yes = ClarificationAnswer(choice="ừ đúng rồi")
    assert as_pressed(yes, asked, can_confirm=True) == ClarificationAnswer(confirm=True)
    assert as_pressed(yes, asked, can_confirm=False) == yes  # 2 nút: "ừ" không chọn được nút nào
    assert as_pressed(ClarificationAnswer(choice="ừ mà tháng 9"), asked, can_confirm=True).confirm is False
    assert as_pressed(ClarificationAnswer(confirm=True), asked, can_confirm=True).confirm is True


@pytest.mark.parametrize(("typed", "yes"), [("Dạ", True), ("ok nhé", False), ("đúng rồi, ok", True), ("không phải", False), ("rồi", False)])
def test_says_yes(typed, yes):
    assert says_yes(typed) is yes
