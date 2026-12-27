"""Bridge the Gate 1 report builder to injected reconciliation and UC03 reporting."""

from collections.abc import Callable, Sequence
from uuid import uuid4

from src.agents.query_registry import Domain
from src.models.schemas import (
    DomainResult,
    DraftReport,
    EvidenceBundle,
    MetricTable,
    OperationType,
    QueryPlan,
    ReportChecks,
    SourceRef,
    TrendTable,
)
from src.services.comparison_report import is_comparison_report, render_comparison_summary
from src.services.filter_report import render_filter_summary
from src.services.metric_evidence import (
    MetricEvidenceError,
    build_filter_table,
    build_metric_evidence,
    build_metric_table,
    build_rank_table,
    build_trend_table,
    filter_threshold,
    metric_operation,
)
from src.services.metric_report import render_metric_summary
from src.services.rank_report import render_rank_summary
from src.services.report_builder import RawReportBuilder, ReportBuilder
from src.services.report_generator import InvalidEvidenceError, build_draft
from src.services.trend_report import left_out_of, render_trend_summary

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
        """Build a draft report from executed domain results.

        A query / rank / filter metric or trend_analysis plan (or a single-source
        comparison, see metric_operation) is rendered directly from deterministic
        metric evidence without the UC03 generator. Other plans go to the fallback
        builder or to UC03 reconciliation as before; a comparison then gets its rendered text.

        Args:
            plan: The query plan that produced the results.
            domain_results: The executed query results to reconcile.

        Returns:
            The draft generated from the reconciled evidence.

        Raises:
            InvalidEvidenceError: The reconciled or metric evidence is invalid for the plan.
        """
        operation = metric_operation(plan)
        last_op = operation.op if operation else None
        if last_op == OperationType.QUERY_METRIC:
            return self._build_metric_draft(plan, domain_results)
        if last_op == OperationType.RANK_METRIC:
            return self._build_rank_draft(plan, domain_results)
        if last_op == OperationType.FILTER_METRIC:
            return self._build_filter_draft(plan, domain_results)
        if last_op == OperationType.TREND_ANALYSIS:
            return self._build_trend_draft(plan, domain_results)
        if self._fallback is not None and (
            set(plan.domains) != {Domain.MARKETING, Domain.SALES}
            or not any(operation.op == OperationType.FLAG_ROAS_GAP for operation in plan.operations)
        ):
            draft = self._fallback.build(plan, domain_results)
            return _with_comparison_summary(draft, plan, domain_results) if is_comparison_report(plan) else draft
        evidence = self._build_evidence(plan, domain_results)
        return build_draft(plan, evidence)

    @staticmethod
    def _build_metric_draft(plan: QueryPlan, domain_results: Sequence[DomainResult]) -> DraftReport:
        """Render a query_metric draft and its per-campaign table from deterministic metric evidence."""
        try:
            metric_evidence = build_metric_evidence(plan, domain_results)
            metric_table = build_metric_table(plan, domain_results)
        except MetricEvidenceError as exc:
            raise InvalidEvidenceError(str(exc)) from exc
        summary = render_metric_summary(metric_evidence)
        return _deterministic_draft(plan, domain_results, summary, metric_table=metric_table)

    @staticmethod
    def _build_rank_draft(plan: QueryPlan, domain_results: Sequence[DomainResult]) -> DraftReport:
        """Render a rank_metric draft from the ranked per-campaign table."""
        try:
            ranked = build_rank_table(plan, domain_results)
        except MetricEvidenceError as exc:
            raise InvalidEvidenceError(str(exc)) from exc
        args = plan.operations[-1].args
        summary = render_rank_summary(ranked, limit=args["limit"], direction=args["direction"])
        return _deterministic_draft(plan, domain_results, summary, metric_table=ranked)

    @staticmethod
    def _build_filter_draft(plan: QueryPlan, domain_results: Sequence[DomainResult]) -> DraftReport:
        """Render a filter_metric draft from the rows meeting the plan's threshold."""
        try:
            operator, threshold = filter_threshold(plan)
            filtered = build_filter_table(plan, domain_results)
        except MetricEvidenceError as exc:
            raise InvalidEvidenceError(str(exc)) from exc
        summary = render_filter_summary(filtered, operator=operator, threshold=threshold)
        return _deterministic_draft(plan, domain_results, summary, metric_table=filtered)

    @staticmethod
    def _build_trend_draft(plan: QueryPlan, domain_results: Sequence[DomainResult]) -> DraftReport:
        """Render a trend_analysis draft from the campaign × period table."""
        try:
            trend = build_trend_table(plan, domain_results)
            left_out = left_out_of(trend, plan, domain_results)
        except MetricEvidenceError as exc:
            raise InvalidEvidenceError(str(exc)) from exc
        summary = render_trend_summary(trend, add_up=not is_comparison_report(plan), left_out=left_out)
        return _deterministic_draft(plan, domain_results, summary, trend_table=trend)

    def sources(self, plan: QueryPlan) -> list[SourceRef]:
        """List the source references for a query plan.

        Args:
            plan: The query plan whose sources are requested.

        Returns:
            The source references supplied by the configured builder.
        """
        return self._source_builder.sources(plan)


def _with_comparison_summary(draft: DraftReport, plan: QueryPlan, domain_results: Sequence[DomainResult]) -> DraftReport:
    """Give a comparison draft its rendered text; a draft with a failed grain check stays without one."""
    if draft.evidence.checks.grain != "pass":
        return draft
    try:
        summary = render_comparison_summary(plan, domain_results)
    except MetricEvidenceError as exc:
        raise InvalidEvidenceError(str(exc)) from exc
    checks = draft.evidence.checks.model_copy(update={"number": "pass"})
    evidence = draft.evidence.model_copy(update={"checks": checks})
    return draft.model_copy(update={"summary_text": summary, "evidence": evidence})


def _deterministic_draft(
    plan: QueryPlan,
    domain_results: Sequence[DomainResult],
    summary: str,
    *,
    metric_table: MetricTable | None = None,
    trend_table: TrendTable | None = None,
) -> DraftReport:
    """Wrap a deterministic summary and its table in a Gate 2 draft (Number check passes by construction)."""
    return DraftReport(
        report_id=f"rp_{uuid4().hex[:12]}",
        summary_text=summary,
        evidence=EvidenceBundle(
            plan_revision=plan.revision,
            domain_results=list(domain_results),
            rows=[],
            metric_table=metric_table,
            trend_table=trend_table,
            checks=ReportChecks(grain="pass", number="pass"),
        ),
    )
