"""Select a grounding policy for the report types supported by the workflow."""

from src.models.schemas import EvidenceBundle, QueryPlan
from src.services import report_grounding_uc03
from src.services.report_builder import _query_result_counts, _summary
from src.services.report_grounding import GroundingResult
from src.services.report_regeneration import _EMPTY_SUMMARY


def validate_summary(
    summary: str, evidence: EvidenceBundle, plan: QueryPlan | None, *, require_all_periods: bool = False
) -> GroundingResult:
    if report_grounding_uc03.applies(evidence, plan):
        return report_grounding_uc03.validate_uc03_summary(summary, evidence, plan, require_all_periods=require_all_periods)
    if not evidence.rows and not evidence.thresholds:
        if summary == _EMPTY_SUMMARY:
            return GroundingResult(True)
        if plan is not None:
            if summary in {
                _query_result_counts(plan, evidence.domain_results),
                _summary(plan, evidence.domain_results, "pass"),
            }:
                return GroundingResult(True)
    return GroundingResult(False, "unsupported_claim", "No grounding policy can verify the claims in this summary.")
