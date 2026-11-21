"""Bridge the Gate 1 report builder to injected reconciliation and UC03 reporting."""

from collections.abc import Callable, Sequence

from src.models.schemas import DomainResult, DraftReport, EvidenceBundle, QueryPlan, SourceRef
from src.services.report_builder import RawReportBuilder, ReportBuilder
from src.services.report_generator import build_draft

BuildEvidence = Callable[[QueryPlan, Sequence[DomainResult]], EvidenceBundle]


class ReportBuilderAdapter(ReportBuilder):
    """Hand executed query results to C and pass its bundle directly to B."""

    def __init__(self, build_evidence: BuildEvidence) -> None:
        self._build_evidence = build_evidence
        self._source_builder = RawReportBuilder()

    def build(self, plan: QueryPlan, domain_results: Sequence[DomainResult]) -> DraftReport:
        evidence = self._build_evidence(plan, domain_results)
        return build_draft(plan, evidence)

    def sources(self, plan: QueryPlan) -> list[SourceRef]:
        return self._source_builder.sources(plan)
