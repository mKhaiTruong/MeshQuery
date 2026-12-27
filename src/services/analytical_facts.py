"""Build renderer-independent facts from a snapshot accepted by GR03."""

import hashlib
import json
from decimal import Decimal

from src.agents.query_registry import METRIC_REGISTRY, Domain
from src.models.schemas import EvidenceBundle, Operation, OperationType, QueryPlan
from src.services.analytical_schema import AnalyticalFact, AnalyticalFactSet, AnalyticalScope, FactSource, FactValue
from src.services.metric_evidence import MetricEvidenceError, _load, filter_threshold
from src.services.report_artifact_validation import METRIC_REPORT_OPS, report_operation
from src.services.report_grounding import validate_report_artifacts

_ZERO = Decimal(0)
_ALL = "all_campaigns"
_SELECTED = "matched_campaigns"
_ELIGIBLE = "campaigns_with_spend"


class AnalyticalEvidenceError(ValueError):
    """A plan or evidence snapshot cannot be used to construct reliable facts."""


def _json(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def _digest(value) -> str:
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def _measure(value, state="observed") -> FactValue:
    return FactValue(value=Decimal(str(value)) if value is not None else None, state=state)


class _FactBuilder:
    def __init__(self, plan: QueryPlan, evidence: EvidenceBundle, scope: AnalyticalScope):
        self.plan = plan
        self.evidence = evidence
        self.scope = scope
        self.periods = tuple(sorted({query.period for query in plan.queries}))
        self.loaded = {}
        self.facts = []

    def load(self, metric, periods):
        key = (metric, periods)
        if key not in self.loaded:
            required = METRIC_REGISTRY[metric].domains
            queries = [q for q in self.plan.queries if q.period in periods and q.domain in required]
            if set(q.domain for q in queries) != required:
                raise MetricEvidenceError("missing_metric_domain")
            ids = {q.query_id for q in queries}
            args = {"metric": metric, "scope": self.scope.metric_scope or "campaign"}
            if len(periods) > 1:
                args["period"] = self.plan.operations[-1].args["period"]
            # A calculation view selects the approved queries for this metric;
            # it never changes a query or executes a new one.
            view = self.plan.model_copy(update={
                "queries": queries, "operations": [Operation(op=OperationType.QUERY_METRIC, args=args)],
            })
            results = [r for r in self.evidence.domain_results if r.query_id in ids]
            self.loaded[key] = _load(view, results, frozenset({OperationType.QUERY_METRIC}))
        return self.loaded[key]

    def sources(self, metric, periods, *, role="value"):
        definition = METRIC_REGISTRY[metric]
        numerator, denominator = definition.inputs or (None, None)
        sources = []
        for q in sorted(self.plan.queries, key=lambda query: (query.period, query.domain, query.query_id)):
            if q.period not in periods or q.domain not in definition.domains:
                continue
            roles = [role]
            if numerator and role in {"value", "base", "target"}:
                roles = []
                if q.domain in METRIC_REGISTRY[numerator].domains:
                    roles.append("numerator")
                if q.domain in METRIC_REGISTRY[denominator].domains:
                    roles.append("denominator")
            sources.extend(FactSource(query_id=q.query_id, domain=q.domain, period=q.period, role=r) for r in roles)
        return tuple(sources)

    def add(
        self, kind, metric, subject, periods, unit, *, measure=None, inputs=(None, None),
        relation=None, decision=None, sources=None, population=False,
    ):
        subject_kind = "population" if population else "campaign"
        fact_id = "af1_" + _digest((self.scope.plan_key, kind, metric, subject_kind, subject, periods))
        self.facts.append(AnalyticalFact(
            fact_id=fact_id, kind=kind, metric=metric, subject=subject, subject_kind=subject_kind, periods=periods,
            scope=self.scope, unit=unit, measure=measure, numerator=inputs[0], denominator=inputs[1],
            relation=relation, decision=decision, provenance=sources or self.sources(metric, periods),
        ))

    def metric(self, kind, metric, campaign, periods, value, *, present=True, reconciled=False):
        loaded = self.load(metric, periods)
        population = campaign is None
        keys = loaded.campaigns if population else ({campaign} if present else set())
        state = "observed" if value is not None else "undefined" if keys else "missing"
        operands = (None, None)
        is_ratio = bool(METRIC_REGISTRY[metric].inputs)
        if is_ratio and keys:
            numerator, denominator = loaded.inputs
            domain = next(iter(METRIC_REGISTRY[numerator].domains))
            missing = keys - loaded.values[domain].keys()
            numerator_state = "imputed_zero" if missing == keys else "includes_imputation" if missing else "observed"
            operands = (
                _measure(sum((loaded.value_of(numerator, key) for key in keys), _ZERO), numerator_state),
                _measure(sum((loaded.value_of(denominator, key) for key in keys), _ZERO)),
            )
            if value is not None:
                state = numerator_state
        elif reconciled and metric == "reconciled_revenue" and value is not None and campaign not in loaded.campaigns:
            state = "imputed_zero"
        source_role = {"base_value": "base", "target_value": "target"}.get(kind, "value")
        sources = self.sources(metric, periods, role=source_role)
        if reconciled and metric == "reconciled_revenue":
            sources += tuple(
                FactSource(query_id=q.query_id, domain=q.domain, period=q.period, role="population")
                for q in self.plan.queries if q.domain == Domain.MARKETING and q.period in periods
            )
        measure = _measure(value, state)
        self.add(
            kind, metric, _ALL if population else campaign, periods, "ratio" if is_ratio else "VND",
            measure=measure, inputs=operands, sources=sources, population=population,
        )
        return self.facts[-1]

    def metric_tables(self, operation):
        table = self.evidence.metric_table
        metric = table.metric
        for index, row in enumerate(table.rows, 1):
            self.metric("metric_value", metric, row.campaign_id, self.periods, row.value)
            if operation == OperationType.RANK_METRIC:
                self.add(
                    "rank", metric, row.campaign_id, self.periods, "position", measure=_measure(index),
                    sources=self.sources(metric, self.periods, role="population"),
                )
        if operation == OperationType.FILTER_METRIC:
            operator, threshold = filter_threshold(self.plan)
            self.add(
                "filter_threshold", metric, _SELECTED, self.periods, table.unit, measure=_measure(threshold),
                relation=operator, population=True,
            )
            self.add(
                "match_count", metric, _SELECTED, self.periods, "count", measure=_measure(len(table.rows)), population=True,
            )
        if operation in {OperationType.RANK_METRIC, OperationType.FILTER_METRIC}:
            loaded = self.load(metric, self.periods)
            excluded = loaded.campaigns - {row.campaign_id for row in table.rows}
            undefined = []
            rejected = []
            for campaign in sorted(excluded):
                value = loaded.metric_value(campaign)
                if value is None:
                    undefined.append(campaign)
                elif operation == OperationType.FILTER_METRIC:
                    rejected.append((abs(value - threshold), campaign, value))
            for campaign in undefined[:2]:
                self.metric("excluded_value", metric, campaign, self.periods, None)
            for _, campaign, value in sorted(rejected)[:2]:
                self.metric("excluded_value", metric, campaign, self.periods, value)
        if operation == OperationType.QUERY_METRIC:
            loaded = self.load(metric, self.periods)
            if self.scope.metric_scope == "total" or not METRIC_REGISTRY[metric].inputs:
                self.metric("total", metric, None, self.periods, loaded.total())
            companion = {"ad_spend": "attributed_revenue", "attributed_revenue": "ad_spend"}.get(metric)
            if companion:
                try:
                    extra = self.load(companion, self.periods)
                except MetricEvidenceError:
                    return  # Optional columns do not invalidate the original metric.
                for campaign in sorted(extra.campaigns):
                    self.metric("metric_value", companion, campaign, self.periods, extra.metric_value(campaign))
                self.metric("total", companion, None, self.periods, extra.total())

    def trend(self):
        table = self.evidence.trend_table
        for index, period in enumerate(table.periods):
            periods = (period,)
            loaded = self.load(table.metric, periods)
            self.metric("total", table.metric, None, periods, table.totals[index])
            for row in table.rows:
                self.metric(
                    "metric_value", table.metric, row.campaign_id, periods, row.values[index],
                    present=row.campaign_id in loaded.campaigns,
                )

    def compare(self):
        rows = {(row.period, row.campaign_id) for row in self.evidence.rows}
        if self.evidence.comparisons is not None:
            for item in self.evidence.comparisons:
                self.comparison(
                    item.metric, item.campaign_id, item.base_period, item.target_period,
                    (item.base_value, item.target_value, item.diff),
                    present=((item.base_period, item.campaign_id) in rows, (item.target_period, item.campaign_id) in rows),
                    reconciled=True,
                )
            return
        args = self.plan.operations[-1].args
        base, target = args["base"], args["target"]
        for metric in dict.fromkeys(args.get("metrics", self.plan.metrics)):
            if metric not in METRIC_REGISTRY:
                continue
            try:
                before, after = self.load(metric, (base,)), self.load(metric, (target,))
            except MetricEvidenceError:
                continue  # A raw compare report can lack usable metric columns.
            for campaign in sorted(before.campaigns | after.campaigns):
                present = campaign in before.campaigns, campaign in after.campaigns
                b = before.metric_value(campaign) if present[0] else None
                t = after.metric_value(campaign) if present[1] else None
                diff = t - b if b is not None and t is not None else None
                self.comparison(metric, campaign, base, target, (b, t, diff), present=present)

    def comparison(self, metric, campaign, base, target, values, *, present, reconciled=False):
        b, t, diff = values
        before = self.metric("base_value", metric, campaign, (base,), b, present=present[0], reconciled=reconciled)
        after = self.metric("target_value", metric, campaign, (target,), t, present=present[1], reconciled=reconciled)
        if diff is not None:
            imputed = any(item.measure.state in {"imputed_zero", "includes_imputation"} for item in (before, after))
            self.add(
                "difference", metric, campaign, (base, target), "ratio" if METRIC_REGISTRY[metric].inputs else "VND",
                measure=_measure(diff, "includes_imputation" if imputed else "observed"), relation="difference",
                sources=before.provenance + after.provenance,
            )

    def change_totals(self):
        """Use only complete, observed populations for directional shares of additive metrics."""
        groups = {}
        for fact in self.facts:
            if fact.kind in {"base_value", "target_value", "difference"} and fact.unit == "VND":
                groups.setdefault(fact.metric, []).append(fact)
        for metric, group in groups.items():
            if any(fact.measure.state != "observed" for fact in group):
                continue
            differences = [fact for fact in group if fact.kind == "difference"]
            if not differences or len(group) != 3 * len(differences):
                continue
            exemplar = differences[0]
            for sign, subject in ((1, "increases"), (-1, "decreases")):
                total = sum(sign * fact.measure.value for fact in differences if sign * fact.measure.value > 0)
                if total:
                    self.add("directional_change_total", metric, subject, exemplar.periods, "VND",
                             measure=_measure(total), sources=exemplar.provenance, population=True)

    def uc03(self):
        for row in self.evidence.rows:
            periods = (row.period,)
            self.metric("metric_value", "reported_roas", row.campaign_id, periods, row.reported_roas, reconciled=True)
            self.metric("metric_value", "reconciled_roas", row.campaign_id, periods, row.reconciled_roas, reconciled=True)
            if row.ad_spend > 0:
                self.add(
                    "uc03_flag", "reconciled_roas", row.campaign_id, periods, "boolean", decision=row.flagged,
                    sources=self.sources("reconciled_roas", periods, role="population"),
                )
        for period, threshold in (self.evidence.thresholds or {}).items():
            for kind, metric, unit, value in (
                ("median", "reported_roas", "ratio", threshold.reported_roas_median),
                ("eligible_count", "reported_roas", "count", threshold.campaigns_with_spend),
                ("low_ratio", "reconciled_roas", "ratio", threshold.low_ratio),
            ):
                self.add(kind, metric, _ELIGIBLE, (period,), unit, measure=_measure(value), population=True)
        if self.evidence.comparisons is not None:
            self.compare()


def build_analytical_facts(plan: QueryPlan, evidence: EvidenceBundle) -> AnalyticalFactSet:
    """Validate the snapshot with GR03 and expose facts without changing any report."""
    result = validate_report_artifacts(plan, evidence)
    if not result.passed:
        raise AnalyticalEvidenceError(f"{result.code}: {result.detail}")
    operation = report_operation(plan)
    if operation not in METRIC_REPORT_OPS | {OperationType.COMPARE_PERIOD, OperationType.FLAG_ROAS_GAP}:
        raise AnalyticalEvidenceError("unsupported_fact_intent")
    args = plan.operations[-1].args
    if args.get("scope") == "channel":  # facts name campaigns; one row per channel has no campaign to point at
        raise AnalyticalEvidenceError("unsupported_fact_intent")
    plan_key = _digest((
        plan.revision, plan.metrics, sorted(plan.domains), plan.params.model_dump(mode="json"),
        [op.model_dump(mode="json") for op in plan.operations],
        [q.model_dump(mode="json", exclude={"est_cost"}) for q in plan.queries],
    ))
    scope = AnalyticalScope(
        plan_key=plan_key, plan_revision=plan.revision,
        intent="UC03" if operation == OperationType.FLAG_ROAS_GAP else operation.value,
        domains=tuple(sorted(plan.domains)), periods=tuple(sorted({query.period for query in plan.queries})),
        channels=tuple(plan.params.channels or ()),
        exclude_channels=tuple(plan.params.exclude_channels or ()),
        metric_scope=args.get("scope") if operation == OperationType.QUERY_METRIC else None,
        rank_limit=args.get("limit") if operation == OperationType.RANK_METRIC else None,
        rank_direction=args.get("direction") if operation == OperationType.RANK_METRIC else None,
    )
    builder = _FactBuilder(plan, evidence, scope)
    if operation == OperationType.FLAG_ROAS_GAP:
        builder.uc03()
    elif operation == OperationType.COMPARE_PERIOD:
        builder.compare()
        builder.change_totals()
    elif operation == OperationType.TREND_ANALYSIS:
        builder.trend()
    else:
        builder.metric_tables(operation)
    raw = [
        (r.query_id, r.domain, r.columns, sorted(r.rows, key=_json))
        for r in sorted(evidence.domain_results, key=lambda item: item.query_id)
    ]
    return AnalyticalFactSet(evidence_id="ev1_" + _digest((plan_key, raw)), scope=scope,
                             facts=tuple(sorted(builder.facts, key=lambda fact: fact.fact_id)))
