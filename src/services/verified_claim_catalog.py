"""Bounded, renderer-independent claim candidates for offline evaluation."""

from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal
from itertools import islice, zip_longest
from statistics import median
from typing import Literal

from pydantic import BaseModel, ConfigDict

from src.models.schemas import EvidenceBundle, QueryPlan
from src.services.analytical_facts import _digest, build_analytical_facts
from src.services.analytical_schema import AnalyticalClaim, AnalyticalFact, AnalyticalScope, ClaimOperand, FactValue
from src.services.claim_validation import validate_claims

MAX_CATALOG_SIZE = 32
_PER_OPERATION = 8


class VerifiedClaimCatalog(BaseModel):
    model_config = ConfigDict(frozen=True)

    schema_version: Literal[1] = 1
    evidence_id: str
    scope: AnalyticalScope
    claims: tuple[AnalyticalClaim, ...]
    facts: tuple[AnalyticalFact, ...]


def _observed(fact):
    return fact.measure is not None and fact.measure.state == "observed"


def _relative(left, right):
    return "lt" if left < right else "gt" if left > right else "eq"


class _Candidates:
    def __init__(self, verified):
        self.verified = verified
        self.by_kind = defaultdict(list)
        self.pending = defaultdict(dict)
        for fact in verified.facts:
            self.by_kind[fact.kind].append(fact)

    def add(self, operation, relation, *facts, **result):
        bucket = self.pending[operation]
        if len(bucket) >= _PER_OPERATION:
            return
        fact_ids = tuple(f.fact_id for f in facts)
        key = (operation, relation, fact_ids)
        if key in bucket:
            return
        bucket[key] = AnalyticalClaim(
            claim_id="ac1_" + _digest((self.verified.evidence_id, key)),
            evidence_id=self.verified.evidence_id,
            operation=operation, relation=relation, fact_ids=fact_ids,
            operands=tuple(
                ClaimOperand.model_validate(f.model_dump(include=set(ClaimOperand.model_fields))) for f in facts
            ),
            **result,
        )

    def change(self, operation, value, first, second, *, metric=None, state="observed", unit=None):
        if value != 0:
            self.add(
                operation, "difference", first, second, expected=FactValue(value=value, state=state),
                result_metric=metric or first.metric, result_unit=unit or first.unit,
                allow_imputed=state == "includes_imputation",
            )

    def coverage(self):
        seen = set()
        counterparts = {
            (kind, f.metric, f.subject): f
            for kind in ("base_value", "target_value") for f in self.by_kind[kind] if _observed(f)
        }
        trend_context = {}
        if self.verified.scope.intent == "trend_analysis":
            for f in sorted(self.by_kind["metric_value"], key=lambda f: f.periods):
                if _observed(f):
                    trend_context.setdefault((f.metric, f.subject), f)
        for kind in ("excluded_value", "metric_value", "total", "base_value", "target_value"):
            for fact in self.by_kind[kind]:
                state = fact.measure.state
                key = (fact.metric, fact.subject, state, fact.periods)
                if state == "observed" or key in seen:
                    continue
                seen.add(key)
                self.add(
                    "assertion", "asserts", fact, expected=fact.measure,
                    allow_imputed=state in {"imputed_zero", "includes_imputation"},
                )
                opposite = {"base_value": "target_value", "target_value": "base_value"}.get(kind)
                other = counterparts.get((opposite, fact.metric, fact.subject))
                if other is None and kind == "metric_value":
                    other = trend_context.get((fact.metric, fact.subject))
                if other is not None:
                    self.add("assertion", "asserts", other, expected=other.measure)
        affected = {metric for metric, *_ in seen}
        for fact in self.by_kind["metric_value"]:
            if fact.metric in affected and _observed(fact) and fact.measure.value == 0:
                self.add("assertion", "asserts", fact, expected=fact.measure)
        for kind in ("match_count", "eligible_count"):
            for fact in self.by_kind[kind][:1]:
                self.add("assertion", "asserts", fact, expected=fact.measure)

    def query(self):
        groups = defaultdict(list)
        for fact in self.by_kind["metric_value"]:
            if _observed(fact):
                groups[fact.metric, fact.periods].append(fact)
        leaders_by_period = defaultdict(dict)
        for (_, periods), members in groups.items():
            if members[0].unit == "VND" and len(members) >= 2:
                for member in sorted(members, key=lambda f: (-f.measure.value, f.subject))[:2]:
                    leaders_by_period[periods][member.subject] = None
        for total in self.by_kind["total"]:
            members = groups[total.metric, total.periods]
            if total.unit != "VND" or not _observed(total) or total.measure.value <= 0 or len(members) < 2:
                continue
            # GR05 independently verifies that the population is complete and nonnegative.
            by_subject = {f.subject: f for f in members}
            for subject in leaders_by_period[total.periods]:
                member = by_subject.get(subject)
                if member is not None and member.measure.value >= 0:
                    share = (member.measure.value / total.measure.value).quantize(
                        Decimal("0.000001"), rounding=ROUND_HALF_UP,
                    )
                    self.add(
                        "contribution_share", "share", member, total, expected=FactValue(value=share),
                        result_metric=member.metric, result_unit="ratio",
                    )
        for members in groups.values():
            if len(members) < 2:
                continue
            high = max(members, key=lambda f: f.measure.value)
            low = min(members, key=lambda f: f.measure.value)
            self.change("difference", high.measure.value - low.measure.value, high, low)

    def compare(self):
        base = {(f.metric, f.subject): f for f in self.by_kind["base_value"]}
        target = {(f.metric, f.subject): f for f in self.by_kind["target_value"]}
        observed = [f for f in self.by_kind["difference"] if _observed(f) and f.measure.value != 0]
        groups = defaultdict(list)
        for fact in observed:
            groups[fact.metric].append(fact)
        totals = {(f.metric, f.subject): f for f in self.by_kind["directional_change_total"]}
        for metric, group in groups.items():
            for direction in (1, -1):
                leaders = sorted((f for f in group if direction * f.measure.value > 0),
                                 key=lambda f: -direction * f.measure.value)[:2]
                for fact in leaders:
                    key = (fact.metric, fact.subject)
                    self.change("difference", fact.measure.value, target[key], base[key])
                total = totals.get((metric, "increases" if direction > 0 else "decreases"))
                if total is not None and leaders and abs(leaders[0].measure.value) < total.measure.value:
                    share = (abs(leaders[0].measure.value) / total.measure.value).quantize(
                        Decimal("0.000001"), rounding=ROUND_HALF_UP,
                    )
                    self.add("change_share", "share", leaders[0], total, expected=FactValue(value=share),
                             result_metric=metric, result_unit="ratio")

    def rank(self):
        positions = sorted(self.by_kind["rank"], key=lambda f: f.measure.value)
        if len(positions) < 2:
            return
        values = {f.subject: f for f in self.by_kind["metric_value"] if _observed(f)}
        self.add("ranking", "ordered_before", *positions[:2])
        pairs = [(values[a.subject], values[b.subject]) for a, b in zip(positions, positions[1:])
                 if a.subject in values and b.subject in values]
        if pairs:
            def gap(pair):
                return abs(pair[0].measure.value - pair[1].measure.value)

            widest = max(pairs, key=gap)
            narrowest = min(pairs, key=gap)
            for a, b in (pairs[0], widest, narrowest):
                if a.measure.value == b.measure.value:
                    self.add("comparison", "eq", a, b)
                else:
                    self.change("difference", a.measure.value - b.measure.value, a, b)

    def filter(self):
        for threshold in self.by_kind["filter_threshold"]:
            closest = sorted(
                (f for f in self.by_kind["metric_value"] if _observed(f)),
                key=lambda f: (abs(f.measure.value - threshold.measure.value), f.subject),
            )[:2]
            for member in closest:
                self.add("threshold", threshold.relation, member, threshold)
            rejected = sorted(
                (f for f in self.by_kind["excluded_value"] if _observed(f)),
                key=lambda f: (abs(f.measure.value - threshold.measure.value), f.subject),
            )[:2]
            for member in closest + rejected:
                relation = _relative(member.measure.value, threshold.measure.value)
                if member.kind == "excluded_value" or relation != threshold.relation:
                    self.add("threshold_relation", relation, member, threshold)

    def trend(self):
        groups = defaultdict(list)
        for kind in ("total", "metric_value"):
            for fact in self.by_kind[kind]:
                groups[kind, fact.metric, fact.subject].append(fact)
        moving = any(len({f.measure.value for f in series if _observed(f)}) > 1
                     for (kind, _, _), series in groups.items() if kind == "metric_value")
        for series in groups.values():
            series.sort(key=lambda f: f.periods)
            before, after = series[0], series[-1]
            if len(series) >= 2 and _observed(before) and _observed(after):
                self.change("endpoint_change", after.measure.value - before.measure.value, before, after)
            if before.kind == "total" and moving and all(_observed(f) for f in series):
                if len({f.measure.value for f in series}) == 1:
                    self.add("trend", "eq", *series)
                if len(series) >= 3:
                    steps = [(b.measure.value - a.measure.value, a, b) for a, b in zip(series, series[1:])]
                    delta, a, b = max(steps, key=lambda step: abs(step[0]))
                    self.change("endpoint_change", delta, a, b)
            for a, b, c in zip(series, series[1:], series[2:]):
                if not all(_observed(f) for f in (a, b, c)):
                    continue
                left, middle, right = (f.measure.value for f in (a, b, c))
                if middle > max(left, right):
                    self.add("reversal", "peak", a, b, c)
                elif middle < min(left, right):
                    self.add("reversal", "trough", a, b, c)

    def uc03(self):
        values = {(f.metric, f.subject, f.periods): f for f in self.by_kind["metric_value"]}
        thresholds = {f.periods: f for f in self.by_kind["low_ratio"]}
        medians = {f.periods: f for f in self.by_kind["median"]}
        gaps = []
        conditions = []
        for flag in self.by_kind["uc03_flag"]:
            reported = values["reported_roas", flag.subject, flag.periods]
            reconciled = values["reconciled_roas", flag.subject, flag.periods]
            if _observed(reported) and _observed(reconciled):
                factor = thresholds[flag.periods]
                delta = reconciled.numerator.value - reported.numerator.value * factor.measure.value
                conditions.append((abs(delta) / reported.denominator.value, flag, reported, reconciled, factor, delta))
                if flag.decision:
                    gaps.append((reported.measure.value - reconciled.measure.value, flag, reported, reconciled))
        for value, flag, reported, reconciled in sorted(gaps, key=lambda entry: -entry[0])[:2]:
            self.change("roas_gap", value, reported, reconciled, metric="roas_gap")
            self.add("threshold", "lt", reconciled, reported, thresholds[flag.periods])
        for flag in (f for f in self.by_kind["uc03_flag"] if f.decision):
            self.add("assertion", "asserts", flag, expected_decision=True)
        eligible = defaultdict(list)
        for fact in self.by_kind["metric_value"]:
            if fact.metric == "reported_roas" and _observed(fact):
                eligible[fact.periods].append(fact.numerator.value / fact.denominator.value)
        midpoints = {periods: median(numbers) for periods, numbers in eligible.items()}
        boundary = sorted(conditions, key=lambda entry: entry[0])[:2]
        flagged = [entry for entry in conditions if entry[1].decision][:2]
        for _, flag, reported, reconciled, factor, delta in boundary + flagged:
            midpoint = midpoints[flag.periods]
            score = reported.numerator.value / reported.denominator.value
            self.add("uc03_condition", _relative(score, midpoint), reported, medians[flag.periods])
            inputs = (reconciled, reported, factor)
            relation = _relative(delta, Decimal(0))
            if ("threshold", relation, tuple(f.fact_id for f in inputs)) not in self.pending["threshold"]:
                self.add("uc03_condition", relation, *inputs)
            self.add("assertion", "asserts", flag, expected_decision=flag.decision)


def build_verified_claim_catalog(
    plan: QueryPlan, evidence: EvidenceBundle, *, limit: int = 16,
) -> VerifiedClaimCatalog:
    """Select bounded candidates, then expose only those accepted by GR05."""
    if type(limit) is not int or not 1 <= limit <= MAX_CATALOG_SIZE:
        raise ValueError(f"limit must be between 1 and {MAX_CATALOG_SIZE}")
    verified = build_analytical_facts(plan, evidence)
    candidates = _Candidates(verified)
    select = {
        "query_metric": candidates.query, "compare_period": candidates.compare,
        "rank_metric": candidates.rank, "filter_metric": candidates.filter,
        "trend_analysis": candidates.trend, "UC03": candidates.uc03,
    }
    select[verified.scope.intent]()
    candidates.coverage()
    ordered = tuple(
        claim for round_ in zip_longest(*(bucket.values() for bucket in candidates.pending.values()))
        for claim in round_ if claim is not None
    )
    verdicts = validate_claims(ordered, plan=plan, evidence=evidence) if ordered else ()
    accepted = (claim for claim, verdict in zip(ordered, verdicts, strict=True) if verdict.passed)
    claims = tuple(islice(accepted, limit))
    references = {ref for claim in claims for ref in claim.fact_ids}
    return VerifiedClaimCatalog(
        evidence_id=verified.evidence_id, scope=verified.scope, claims=claims,
        facts=tuple(fact for fact in verified.facts if fact.fact_id in references),
    )
