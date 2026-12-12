"""Verify Gate 2 summaries against deterministic, evidence-backed renderings."""

from dataclasses import dataclass
from typing import Literal

from pydantic import ValidationError

from src.models.schemas import DraftReport, EvidenceBundle, QueryPlan

GroundingCode = Literal[
    "invalid_schema",
    "empty_summary",
    "evidence_mismatch",
    "invalid_evidence",
    "invalid_provenance",
    "unsupported_period",
    "unsupported_claim",
]


@dataclass(frozen=True)
class GroundingResult:
    passed: bool
    code: GroundingCode | None = None
    detail: str | None = None


def _has_provenance(evidence: EvidenceBundle, plan: QueryPlan | None) -> bool:
    sources = evidence.domain_results
    pairs = {(source.query_id, source.domain) for source in sources}
    if len(pairs) != len(sources) or any(source.status != "ok" or not source.query_id.strip() for source in sources):
        return False
    if plan is not None:
        expected = {(query.query_id, query.domain) for query in plan.queries}
        if len(expected) != len(plan.queries) or pairs != expected:
            return False

    return True


def _invalid_schema(exc: ValidationError) -> GroundingResult:
    fields = sorted({".".join(map(str, item["loc"])) or "report" for item in exc.errors(include_input=False)})
    return GroundingResult(False, "invalid_schema", f"Invalid fields: {', '.join(fields)}")


def validate_report_artifacts(plan: QueryPlan, evidence: EvidenceBundle) -> GroundingResult:
    from src.services.report_artifact_validation import validate_artifacts
    from src.services.report_builder import _grain_check

    if evidence.checks.grain != "pass":
        return GroundingResult(False, "invalid_evidence", "The evidence has a failed grain or Number Check.")
    if not _has_provenance(evidence, plan):
        return GroundingResult(False, "invalid_provenance", "Required query/domain results are missing or invalid.")
    if evidence.plan_revision != plan.revision:
        return GroundingResult(False, "invalid_evidence", "Evidence revision does not match the plan.")
    if any(len(row) != len(result.columns) for result in evidence.domain_results for row in result.rows):
        return GroundingResult(False, "invalid_evidence", "Source rows do not match their columns.")
    if _grain_check(plan, evidence.domain_results) != "pass":
        return GroundingResult(False, "invalid_evidence", "Source periods or keys do not match the plan.")

    return validate_artifacts(plan, evidence)


def _validate_summary_against_evidence(
    summary: str, evidence: EvidenceBundle, plan: QueryPlan | None, *, require_all_periods: bool = False
) -> GroundingResult:
    from src.services.report_builder import _grain_check
    from src.services.report_grounding_policies import validate_summary

    if evidence.checks.grain != "pass":
        return GroundingResult(False, "invalid_evidence", "The evidence has a failed grain or Number Check.")
    if not _has_provenance(evidence, plan):
        return GroundingResult(False, "invalid_provenance", "Required query/domain results are missing or invalid.")
    if plan is not None:
        if evidence.plan_revision != plan.revision:
            return GroundingResult(False, "invalid_evidence", "Evidence revision does not match the plan.")
        if _grain_check(plan, evidence.domain_results) != "pass":
            return GroundingResult(False, "invalid_evidence", "Source periods or keys do not match the plan.")

    return validate_summary(summary, evidence, plan, require_all_periods=require_all_periods)


def validate_report_grounding(
    draft: DraftReport,
    evidence: EvidenceBundle,
    *,
    plan: QueryPlan | None = None,
) -> GroundingResult:
    """Check draft text against a trusted evidence snapshot.

    Supplying the originating plan also verifies query provenance and periods
    for empty result sets. Business-data assertions outside supported renderings
    fail closed, including free-text claims containing otherwise valid numbers.
    """
    try:
        # Revalidate instances too: callers can mutate a Pydantic model after construction.
        checked = DraftReport.model_validate(
            draft.model_dump(warnings=False) if isinstance(draft, DraftReport) else draft
        )
        trusted = EvidenceBundle.model_validate(
            evidence.model_dump(warnings=False) if isinstance(evidence, EvidenceBundle) else evidence
        )
    except ValidationError as exc:
        return _invalid_schema(exc)
    if not checked.summary_text or not checked.summary_text.strip():
        return GroundingResult(False, "empty_summary", "A grounded summary is required.")
    if checked.evidence != trusted:
        return GroundingResult(False, "evidence_mismatch", "Draft evidence differs from the supplied snapshot.")
    if trusted.checks.number == "fail":
        return GroundingResult(False, "invalid_evidence", "The evidence has a failed grain or Number Check.")

    return _validate_summary_against_evidence(checked.summary_text.strip(), trusted, plan)


def validate_final_report_grounding(
    final_summary: str, draft: DraftReport, *, plan: QueryPlan
) -> GroundingResult:
    """Validate publish text using the server's saved draft and originating plan.

    The draft's Number Check describes its old text. A replacement can pass
    its own check while the saved draft retains its original status.
    """
    if not isinstance(final_summary, str):
        return GroundingResult(False, "invalid_schema", "Final summary must be text.")
    summary = final_summary.strip()
    if not summary:
        return GroundingResult(False, "empty_summary", "A grounded summary is required.")
    try:
        checked = DraftReport.model_validate(draft.model_dump(warnings=False))
        checked_plan = QueryPlan.model_validate(plan.model_dump(warnings=False))
    except ValidationError as exc:
        return _invalid_schema(exc)

    return _validate_summary_against_evidence(summary, checked.evidence, checked_plan, require_all_periods=True)
