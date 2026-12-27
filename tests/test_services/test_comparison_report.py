"""So sánh 2 kỳ: lời do code viết có số của cả 2 kỳ, Gate 2 chỉ nhận đúng lời đó."""

import pytest

from src.models.schemas import QueryPlan
from src.services.reconciled_report_builder import ReconciledReportBuilder
from src.services.report_artifact_validation import validate_artifacts
from src.services.report_builder_adapter import ReportBuilderAdapter
from src.services.ticket_adapters import _ground_edited_summary
from tests.test_services.test_trend_report import mkt, sales, trend_plan

RESULTS = [
    mkt(1, "2026-10", [("fb_1", "FB A", 100, 500), ("gg_1", "GG B", 300, 900)]),
    sales(1, "2026-10", [("fb_1", 200), ("gg_1", 900)]),
    mkt(2, "2026-11", [("fb_1", "FB A", 0, 0), ("gg_1", "GG B", 300, 1200)]),
    sales(2, "2026-11", [("gg_1", 750)]),
]


def compare(metric, metrics):
    plan = trend_plan(metric, ("2026-10", "2026-11", "2026-12")).model_dump(mode="json")  # xu hướng cần ≥ 3 kỳ
    plan["queries"] = [query for query in plan["queries"] if query["period"] != "2026-12"]
    plan["operations"][-1:] = [{"op": "compare_period", "args": {"base": "2026-10", "target": "2026-11", "metrics": metrics}}]
    plan["params"] |= {"period_start": "2026-11-01", "period_end": "2026-12-01", "compare_start": "2026-10-01", "compare_end": "2026-11-01"}
    return QueryPlan.model_validate(plan)


def build(plan, results):
    return ReportBuilderAdapter(lambda *_: pytest.fail("không phải UC03"), fallback=ReconciledReportBuilder()).build(plan, results)


def test_two_source_comparison_gets_a_summary_the_analyst_can_approve():
    """Từng để trống lời, còn Gate 2 từ chối mọi lời Analyst gõ → không duyệt được."""
    plan = compare("reconciled_roas", ["reconciled_roas"])
    draft = build(plan, RESULTS)
    assert draft.summary_text == (
        "Reconciled ROAS các kỳ 2026-10 → 2026-11:\n"
        "- Tổng: 2.75 → 2.50 lần\n"
        "- FB A: 2.00 lần → không chi tiền\n"
        "- GG B: 3.00 → 2.50 lần"
    )
    assert draft.evidence.checks.number == "pass"
    assert len(draft.evidence.comparisons) == 2 and len(draft.evidence.rows) == 4  # bảng đối soát vẫn nguyên
    assert validate_artifacts(plan, draft.evidence).passed
    assert _ground_edited_summary(draft.summary_text, draft, plan).passed
    assert not _ground_edited_summary(draft.summary_text.replace("2.75", "3.75"), draft, plan).passed


def test_a_comparison_never_adds_its_two_periods_up():
    """766ea40 in thêm "Cộng 2 tháng" vào so sánh 1 nguồn (tháng 9 với tháng 11): số đúng mà vô nghĩa. Bộ soát số bắt được."""
    plan = compare("ad_spend", ["ad_spend"])
    draft = build(plan, [RESULTS[0], RESULTS[2]])
    assert "- Tổng: 400 → 300 VND" in draft.summary_text and "Cộng" not in draft.summary_text
    assert _ground_edited_summary(draft.summary_text, draft, plan).passed


def test_every_compared_metric_is_reported_from_its_own_sources():
    text = build(compare("reconciled_roas", ["reported_roas", "reconciled_roas"]), RESULTS).summary_text
    assert "Reported ROAS các kỳ 2026-10 → 2026-11:\n- Tổng: 3.50 → 4.00 lần" in text
    assert "\n\nReconciled ROAS các kỳ" in text
