"""Normalizer step 2: one vocabulary per concept (metric labels, comparison words), shared by every guard."""

import re
from pathlib import Path

import pytest

from src.agents.planner_channels import sales_channel_filter_issue
from src.agents.planner_guards.roas_gap_threshold import _named_roas_metrics
from src.agents.planner_metrics import named_metrics
from src.agents.planner_patterns import _strip_accents
from src.agents.planner_periods import _cumulative_wording

AGENTS = Path(__file__).resolve().parents[2] / "src" / "agents"


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("ROAS  Báo cáo tháng 10/2026", {"reported_roas"}),
        ("roas thực tế sau đối soát của Email", {"reconciled_roas"}),
        ("doanh thu quy gán và chi phí quảng cáo", {"attributed_revenue", "ad_spend"}),
        ("doanh thu tháng 10/2026", set()),
    ],
)
def test_named_metrics_folds_text(question: str, expected: set[str]) -> None:
    assert named_metrics(question) == expected


def test_roas_gap_reader_counts_attribution_as_reported_side() -> None:
    question = "chiến dịch nào nhìn hiệu quả theo attribution nhưng yếu theo ROAS đối soát"
    assert _named_roas_metrics(question) == ["reported_roas", "reconciled_roas"]
    assert named_metrics(question) == {"reconciled_roas"}


def test_sales_channel_guard_uses_shared_reader() -> None:
    # Extra spaces / casing used to slip past the guard's own IGNORECASE regex only by luck.
    assert sales_channel_filter_issue("Doanh  Thu Đối Soát tháng 10/2026 của TikTok") is not None


def test_no_module_builds_its_own_metric_label_regex() -> None:
    """Only planner_metrics may turn _QUERY_METRIC_COMPATIBILITY_LABELS into a regex (the "đối sát" drift)."""
    offenders = [
        path.relative_to(AGENTS).as_posix()
        for path in AGENTS.rglob("*.py")
        if path.name not in {"planner_metrics.py", "planner_patterns.py", "planner.py"}
        and re.search(r"_QUERY_METRIC_COMPATIBILITY_LABELS", path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


# Slice 2: comparison words written once (COMPARE_WORDS), folded copies derived by folded_regex.
@pytest.mark.parametrize(
    ("question", "cumulative"),
    [
        ("tổng chi phí tháng 10/2026 vs tháng 11/2026", False),
        ("tổng chi phí tháng 10/2026 versus tháng 11/2026", False),
        ("tổng chi phí tháng 10/2026 so với tháng 11/2026", False),
        ("tổng chi phí tháng 10/2026 và tháng 11/2026", True),
    ],
)
def test_vs_is_a_comparison_not_a_cumulative_sum(question: str, cumulative: bool) -> None:
    assert _cumulative_wording(question) is cumulative


def test_folded_channel_regexes_are_derived_from_accented_ones() -> None:
    from src.agents import planner_channels as channels

    for accented, folded in (
        (channels._CHANNEL_COMPARISON, channels._FOLDED_COMPARISON),
        (channels._OR_WORDS, channels._FOLDED_OR),
        (channels._NEGATION_AFTER, channels._FOLDED_NEGATION_AFTER),
    ):
        assert folded.pattern == _strip_accents(accented.pattern)
    assert channels._FOLDED_COMPARISON.search("so sanh gg voi fb")


# Slice 3: money units come from capability_parameters.MONEY_UNITS only.
def test_outside_single_metric_knows_every_money_unit() -> None:
    from src.agents.capability_parameters import MONEY_UNITS
    from src.agents.planner_metrics import _outside_single_metric

    for unit in MONEY_UNITS:
        assert _outside_single_metric(f"chi phí trên 500 {unit}"), unit


def test_no_module_spells_its_own_money_unit_list() -> None:
    offenders = [
        path.relative_to(AGENTS).as_posix()
        for path in AGENTS.rglob("*.py")
        if path.name != "capability_parameters.py"
        and re.search(r"triệu\|tỷ|trieu\|ty", path.read_text(encoding="utf-8"))
    ]
    assert offenders == []
