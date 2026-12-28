"""A year written next to its month is never asked for again, whatever stands between the two (Khuê typed "tháng 10 - 2026", 2026-12-28)."""

import pytest

from src.agents.question_aliases import normalize_question


@pytest.mark.parametrize("joint", ["/", " - ", "- ", "-", "–", " — ", ".", ". ", ",", ", ", " (", "_", "\\", " | ", ": ", ", năm ", " của năm "])
@pytest.mark.parametrize("head", ["tháng 10", "thang 10", "tháng10", "t10", "T10", "thg 10", "th10", "T.10"])
def test_any_separator_between_month_and_year(head, joint):
    assert normalize_question(f"chi phí quảng cáo {head}{joint}2026 trừ facebook").startswith("chi phí quảng cáo tháng 10/2026")


@pytest.mark.parametrize(
    ("typed", "read"),
    [
        ("roas quý 4 - 2026", "roas quý 4/2026"), ("chi phí tuần 41, 2026", "chi phí tuần 41/2026"), ("chi phí tháng 10 - 26", "chi phí tháng 10/2026"),
        ("chi phí tháng 9 - 2026 so với tháng 10 - 2026", "chi phí tháng 9/2026 so với tháng 10/2026"), ("chi phí tháng 10 (2026)?", "chi phí tháng 10/2026?"),
    ],
)
def test_quarters_weeks_and_two_periods(typed, read):
    assert normalize_question(typed) == read


@pytest.mark.parametrize(
    "typed",
    [
        "chi phí tháng 10 - 20 triệu", "tháng 10 - 26 triệu thì sao", "tháng 10, 2026 đơn", "t10 - 2030 triệu", "chi phí tháng 10 - 26/11/2026", "chi phí 15 tháng 10 - 26 tháng 11",
        "chi phí 10 - 2026", "chi phí tháng 10 và cả năm 2026", "chi phí tháng 10 năm 2026",
    ],
)
def test_money_counts_and_dates_are_not_years(typed):
    assert "10/2026" not in normalize_question(typed)
