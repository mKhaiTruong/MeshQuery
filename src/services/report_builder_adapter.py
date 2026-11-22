"""Bridge the Gate 1 report builder to injected reconciliation and UC03 reporting."""

from collections.abc import Callable, Sequence

from src.models.schemas import DomainResult, DraftReport, EvidenceBundle, QueryPlan, SourceRef
from src.services.report_builder import RawReportBuilder, ReportBuilder
from src.services.report_generator import build_draft

BuildEvidence = Callable[[QueryPlan, Sequence[DomainResult]], EvidenceBundle]


class ReportBuilderAdapter(ReportBuilder):
    """Hand executed query results to C and pass its bundle directly to B."""

    def __init__(self, build_evidence: BuildEvidence) -> None:
        """Initialize the adapter with an evidence builder.

        Args:
            build_evidence: Callable that reconciles executed domain results for a plan.
        """
        self._build_evidence = build_evidence
        self._source_builder = RawReportBuilder()

    def build(self, plan: QueryPlan, domain_results: Sequence[DomainResult]) -> DraftReport:
        """Build a UC03 draft from executed domain results.

        Args:
            plan: The query plan that produced the results.
            domain_results: The executed query results to reconcile.

        Returns:
            The draft generated from the reconciled evidence.

        Raises:
            InvalidEvidenceError: The reconciled evidence is invalid for the plan.
        """
        evidence = self._build_evidence(plan, domain_results)
        return build_draft(plan, evidence)

    def sources(self, plan: QueryPlan) -> list[SourceRef]:
        """List the source references for a query plan.

        Args:
            plan: The query plan whose sources are requested.

        Returns:
            The source references supplied by the raw report builder.
        """
        return self._source_builder.sources(plan)
