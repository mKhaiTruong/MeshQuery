"""Adapter between C's engine and A's ReportBuilder; B supplies the writer."""

from collections.abc import Callable, Sequence
from uuid import uuid4

from src.agents.query_registry import Domain
from src.agents.template_selector import TemplateSelector
from src.models.schemas import DomainResult, DraftReport, QueryPlan, SourceRef
from src.services.reconciliation import ReconciliationEngine
from src.services.report_builder import RawReportBuilder, metric_definition


class ReconciledReportBuilder:
    def __init__(self, new_report_id: Callable[[], str] | None = None):
        self._new_report_id = new_report_id or (lambda: f"rp_{uuid4().hex[:12]}")
        self._engine = ReconciliationEngine()

    def build(self, plan: QueryPlan, domain_results: Sequence[DomainResult]) -> DraftReport:
        if set(plan.domains) != {Domain.MARKETING, Domain.SALES}:
            # UC03 requires both products. Keep single-domain raw output rather
            # than implying reconciled revenue is zero without querying Sales.
            return RawReportBuilder(self._new_report_id).build(plan, domain_results)
        return DraftReport(
            report_id=self._new_report_id(), summary_text=None,
            evidence=self._engine.reconcile(plan, domain_results),
        )

    def sources(self, plan: QueryPlan) -> list[SourceRef]:
        manifest = TemplateSelector().manifest
        templates = {(item.template_id, item.template_version): item for item in manifest.templates}
        sources = []
        seen = set()
        for query in plan.queries:
            key = (query.domain, query.template_id, query.template_version)
            if key in seen:
                continue
            seen.add(key)
            template = templates[(query.template_id, query.template_version)]
            if template.domain != query.domain or not template.tables:
                raise ValueError("Missing or mismatched source tables in template manifest")
            sources.append(SourceRef(
                domain=query.domain, tables=template.tables,
                metric_definition=metric_definition(query.domain, plan.metrics), template_id=query.template_id,
            ))
        return sources
