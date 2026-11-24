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


def validate_report_grounding(
    draft: DraftReport,
    evidence: EvidenceBundle,
    *,
    plan: QueryPlan | None = None,
) -> GroundingResult:
    """Check the final text against a trusted evidence snapshot before Gate 2.

    Supplying the originating plan also verifies query provenance and periods
    for empty result sets. Business-data assertions outside supported renderings
    fail closed, including free-text claims containing otherwise valid numbers.
    """
    from src.services.report_builder import _grain_check
    from src.services.report_grounding_policies import validate_summary

    try:
        # Revalidate instances too: callers can mutate a Pydantic model after construction.
        checked = DraftReport.model_validate(
            draft.model_dump(warnings=False) if isinstance(draft, DraftReport) else draft
        )
        trusted = EvidenceBundle.model_validate(
            evidence.model_dump(warnings=False) if isinstance(evidence, EvidenceBundle) else evidence
        )
    except ValidationError as exc:
        fields = sorted({".".join(map(str, item["loc"])) or "report" for item in exc.errors(include_input=False)})
        return GroundingResult(False, "invalid_schema", f"Invalid fields: {', '.join(fields)}")
    if not checked.summary_text or not checked.summary_text.strip():
        return GroundingResult(False, "empty_summary", "A grounded summary is required.")
    if checked.evidence != trusted:
        return GroundingResult(False, "evidence_mismatch", "Draft evidence differs from the supplied snapshot.")
    if trusted.checks.grain != "pass" or trusted.checks.number == "fail":
        return GroundingResult(False, "invalid_evidence", "The evidence has a failed grain or Number Check.")
    if not _has_provenance(trusted, plan):
        return GroundingResult(False, "invalid_provenance", "Required query/domain results are missing or invalid.")

    if plan is not None:
        if trusted.plan_revision != plan.revision:
            return GroundingResult(False, "invalid_evidence", "Evidence revision does not match the plan.")
        if _grain_check(plan, trusted.domain_results) != "pass":
            return GroundingResult(False, "invalid_evidence", "Source periods or keys do not match the plan.")

    return validate_summary(checked.summary_text.strip(), trusted, plan)
