"""One metric-label reader (normalizer step 2, slice 1): guards must not build their own label regex."""

import re
from pathlib import Path

import pytest

from src.agents.planner_channels import sales_channel_filter_issue
from src.agents.planner_guards.roas_gap_threshold import _named_roas_metrics
from src.agents.planner_metrics import named_metrics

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
