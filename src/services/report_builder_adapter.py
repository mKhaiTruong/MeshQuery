"""Bridge the Gate 1 report builder to injected reconciliation and UC03 reporting."""

from collections.abc import Callable, Sequence

from src.agents.query_registry import Domain
from src.models.schemas import DomainResult, DraftReport, EvidenceBundle, OperationType, QueryPlan, SourceRef
from src.services.report_builder import RawReportBuilder, ReportBuilder
from src.services.report_generator import build_draft

BuildEvidence = Callable[[QueryPlan, Sequence[DomainResult]], EvidenceBundle]


class ReportBuilderAdapter(ReportBuilder):
    """Hand executed query results to C and pass its bundle directly to B."""

    def __init__(self, build_evidence: BuildEvidence, *, fallback: ReportBuilder | None = None) -> None:
        """Initialize the adapter with an evidence builder.

        Args:
            build_evidence: Callable that reconciles executed domain results for a plan.
            fallback: Builder for plans outside UC03 and provider of source references.
        """
        self._build_evidence = build_evidence
        self._fallback = fallback
        self._source_builder = fallback if fallback is not None else RawReportBuilder()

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
        if self._fallback is not None and (
            set(plan.domains) != {Domain.MARKETING, Domain.SALES}
            or not any(operation.op == OperationType.FLAG_ROAS_GAP for operation in plan.operations)
        ):
            return self._fallback.build(plan, domain_results)
        evidence = self._build_evidence(plan, domain_results)
        return build_draft(plan, evidence)

    def sources(self, plan: QueryPlan) -> list[SourceRef]:
        """List the source references for a query plan.

        Args:
            plan: The query plan whose sources are requested.

        Returns:
            The source references supplied by the configured builder.
        """
        return self._source_builder.sources(plan)
