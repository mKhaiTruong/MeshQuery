"""Deterministic writer and Gate 2 check for compare_period reports.

    render_comparison_summary     approved plan + raw results → fixed text (no LLM)
    validate_comparison_summary   Gate 2: an edited summary must equal the rendered text

The text is the trend text over the two periods, once per compared metric ("Reconciled
ROAS các kỳ 2026-10 → 2026-11: …"). Until 2026-12-23 these drafts had no summary, or one
without the metric, and Gate 2 refused anything the Analyst typed.
"""

from collections.abc import Sequence

from src.models.schemas import DomainResult, OperationType, QueryPlan
from src.services.metric_evidence import build_comparison_tables
from src.services.report_grounding import GroundingResult
from src.services.trend_report import left_out_of, render_trend_summary


def is_comparison_report(plan: QueryPlan) -> bool:
    """Tell whether the report is about the comparison itself, not about flagged campaigns (UC03)."""
    operations = [operation.op for operation in plan.operations]
    return bool(operations) and operations[-1] == OperationType.COMPARE_PERIOD and OperationType.FLAG_ROAS_GAP not in operations


def render_comparison_summary(plan: QueryPlan, domain_results: Sequence[DomainResult], *, with_left_out: bool = True) -> str:
    """Render both periods of every compared metric, one block per metric; ``with_left_out`` False = without the revenue no ROAS counts.

    Raises:
        MetricEvidenceError: The results do not match the plan.
    """
    return "\n\n".join(
        render_trend_summary(table, add_up=False, left_out=left_out_of(table, plan, domain_results) if with_left_out else None)
        for table in build_comparison_tables(plan, domain_results)
    )


def validate_comparison_summary(summary: str, plan: QueryPlan, domain_results: Sequence[DomainResult]) -> GroundingResult:
    """Check that an edited comparison summary is exactly the rendered text (outer whitespace ignored; see validate_trend_summary).

    Raises:
        MetricEvidenceError: The results do not match the plan.
    """
    if summary.strip() in {render_comparison_summary(plan, domain_results, with_left_out=note) for note in (True, False)}:
        return GroundingResult(True)
    return GroundingResult(False, "unsupported_claim", "Comparison summary does not match its evidence.")
