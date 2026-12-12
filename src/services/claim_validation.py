"""Evaluate structured claims against server-built facts without rendering text."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, DecimalException
from operator import eq, ge, gt, le, lt
from statistics import median

from pydantic import ValidationError

from src.agents.query_registry import METRIC_REGISTRY
from src.models.schemas import EvidenceBundle, QueryPlan
from src.services.analytical_facts import AnalyticalEvidenceError, build_analytical_facts
from src.services.analytical_schema import AnalyticalClaim, AnalyticalFact, ClaimOperand, FactValue
from src.services.metric_evidence import _ratio

_OPERATORS = {"eq": eq, "gt": gt, "gte": ge, "lt": lt, "lte": le}
_IMPUTED = {"imputed_zero", "includes_imputation"}
_MEASURE_KINDS = {"metric_value", "total", "base_value", "target_value"}
_SHARE_QUANTUM = Decimal("0.000001")


@dataclass(frozen=True)
class ClaimValidationResult:
    claim_id: str
    passed: bool
    code: str | None = None
    detail: str | None = None


class _RejectedError(ValueError):
    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code


def _require(condition, detail, code="unsupported_claim"):
    if not condition:
        raise _RejectedError(code, detail)


def _numeric(measure: FactValue | None, claim: AnalyticalClaim) -> Decimal:
    _require(measure is not None and measure.value is not None, "Missing or undefined operand.", "undefined_value")
    _require(claim.allow_imputed or measure.state == "observed", "Imputed values require explicit opt-in.")
    return measure.value


def _is_full_precision(fact: AnalyticalFact) -> bool:
    return fact.scope.intent == "UC03" or (fact.scope.intent == "compare_period" and len(fact.scope.domains) == 2)


def _operand_shape(fact: AnalyticalFact, operand: ClaimOperand) -> None:
    _require(
        (fact.kind, fact.metric, fact.subject, fact.subject_kind, fact.periods, fact.unit)
        == (operand.kind, operand.metric, operand.subject, operand.subject_kind, operand.periods, operand.unit),
        "Fact reference does not support the specified subject, metric, kind, unit or period.",
        "invalid_scope",
    )
    _require(
        len(operand.provenance) == len(fact.provenance) and set(operand.provenance) == set(fact.provenance),
        "Fact source references do not match the verified provenance.", "invalid_provenance",
    )


def _predicate(claim, actual):
    _require(claim.expected is None and claim.result_metric is None and claim.result_unit is None,
             "A predicate cannot carry a numeric result.")
    desired = True if claim.expected_decision is None else claim.expected_decision
    _require(actual == desired, "The asserted relationship does not hold.")


def _result(claim, value, metric, unit, *, imputed=False):
    state = "includes_imputation" if imputed else "observed"
    _require(
        claim.expected_decision is None and claim.result_metric == metric and claim.result_unit == unit
        and claim.expected == FactValue(value=value, state=state),
        "The declared result, metric, unit or data status differs from the calculation.",
    )


def _comparable(left, right):
    _require(
        left.metric == right.metric and left.unit == right.unit and left.subject_kind == right.subject_kind,
        "Metrics, units or population types are not comparable.", "invalid_scope",
    )
    if {left.kind, right.kind} == {"base_value", "target_value"}:
        _require(
            left.subject == right.subject and left.periods != right.periods,
            "A period comparison requires the same subject and both approved periods.", "invalid_scope",
        )
    else:
        _require(
            left.kind == right.kind and left.kind in {"metric_value", "total"} and left.periods == right.periods,
            "A cross-subject comparison requires comparable measures from the same period.", "invalid_scope",
        )


def _comparison(claim, facts, _):
    _require(len(facts) == 2 and claim.relation in _OPERATORS, "Expected two comparable facts and a comparison.")
    left, right = facts
    _comparable(left, right)
    _predicate(claim, _OPERATORS[claim.relation](_numeric(left.measure, claim), _numeric(right.measure, claim)))


def _difference(claim, facts, _):
    _require(len(facts) == 2 and claim.relation == "difference", "A difference requires two ordered operands.")
    left, right = facts
    _comparable(left, right)
    paired_periods = {left.kind, right.kind} == {"base_value", "target_value"}
    if paired_periods:
        _require(left.kind == "target_value", "Period difference must be target minus base.", "invalid_scope")
    a, b = _numeric(left.measure, claim), _numeric(right.measure, claim)
    # Reconciled comparisons store their deltas after subtraction in float.
    value = Decimal(str(float(a) - float(b))) if paired_periods and _is_full_precision(left) else a - b
    _result(claim, value, left.metric, left.unit,
            imputed=any(f.measure.state in _IMPUTED for f in facts))


def _ratio_claim(claim, facts, _):
    _require(claim.relation == "ratio" and len(facts) in {1, 2}, "A ratio requires named numerator and denominator.")
    definition = METRIC_REGISTRY.get(claim.result_metric)
    _require(definition is not None and bool(definition.inputs), "Unsupported ratio metric.")
    if len(facts) == 1:
        (fact,) = facts
        inputs = claim.ratio_inputs
        _require(
            inputs is not None and fact.metric == claim.result_metric and fact.kind in _MEASURE_KINDS
            and (inputs.numerator_metric, inputs.denominator_metric) == definition.inputs
            and (inputs.numerator, inputs.denominator) == (fact.numerator, fact.denominator),
            "Named ratio inputs do not match the underlying fact.", "invalid_scope",
        )
        a, b = inputs.numerator, inputs.denominator
    else:
        fact, denominator = facts
        _require(
            claim.ratio_inputs is None and (fact.metric, denominator.metric) == definition.inputs
            and fact.kind == denominator.kind and fact.kind in _MEASURE_KINDS
            and fact.unit == denominator.unit == "VND"
            and (fact.subject, fact.subject_kind, fact.periods)
            == (denominator.subject, denominator.subject_kind, denominator.periods),
            "Ratio inputs must use the defined metrics and the same subject and period.", "invalid_scope",
        )
        a, b = fact.measure, denominator.measure
    numerator, spend = _numeric(a, claim), _numeric(b, claim)
    _require(spend > 0, "ROAS requires positive ad spend.", "undefined_value")
    value = Decimal(str(float(numerator / spend))) if _is_full_precision(fact) else _ratio(numerator, spend)
    _result(claim, value, claim.result_metric, "ratio", imputed=a.state in _IMPUTED or b.state in _IMPUTED)


def _contribution_share(claim, facts, known):
    _require(len(facts) == 2 and claim.relation == "share", "Share requires a member and its population total.")
    member, total = facts
    _require(
        member.kind == "metric_value" and member.subject_kind == "campaign"
        and total.kind == "total" and total.subject_kind == "population" and total.subject == "all_campaigns"
        and member.metric == total.metric and member.unit == total.unit == "VND" and member.periods == total.periods,
        "Share denominator is not the total for the member's metric, period and population.", "invalid_scope",
    )
    a, b = _numeric(member.measure, claim), _numeric(total.measure, claim)
    population = [
        _numeric(f.measure, claim) for f in known.values() if f.kind == "metric_value"
        and f.metric == member.metric and f.periods == member.periods
    ]
    _require(b > 0 and a >= 0 and all(value >= 0 for value in population) and sum(population) == b,
             "Contribution share requires a complete, nonnegative population and positive total.", "undefined_value")
    value = (a / b).quantize(_SHARE_QUANTUM, rounding=ROUND_HALF_UP)
    _result(claim, value, member.metric, "ratio")


def _threshold(claim, facts, known):
    condition = claim.operation == "uc03_condition"
    if len(facts) == 2:
        member, threshold = facts
        if threshold.kind == "median":
            _require(
                member.scope.intent == "UC03" and (condition or claim.relation == "gte") and member.kind == "metric_value"
                and member.metric == threshold.metric == "reported_roas" and member.periods == threshold.periods,
                "Median claim requires reported ROAS and the UC03 median for the same period.", "invalid_scope",
            )
            eligible = [
                _numeric(f.numerator, claim) / _numeric(f.denominator, claim)
                for f in known.values() if f.metric == "reported_roas" and f.kind == "metric_value"
                and f.periods == member.periods and f.denominator is not None and f.denominator.value > 0
            ]
            spend = _numeric(member.denominator, claim)
            _require(spend > 0 and bool(eligible), "UC03 median requires campaigns with positive spend.", "undefined_value")
            _predicate(claim, _OPERATORS[claim.relation](_numeric(member.numerator, claim) / spend, median(eligible)))
            return
        _require(
            not condition and member.scope.intent == "filter_metric" and member.kind == "metric_value"
            and threshold.kind == "filter_threshold" and threshold.relation == claim.relation
            and claim.relation in _OPERATORS and member.metric == threshold.metric
            and member.periods == threshold.periods and member.unit == threshold.unit,
            "Filter claim must use the approved threshold, operator, metric and period.", "invalid_scope",
        )
        _predicate(claim, _OPERATORS[claim.relation](_numeric(member.measure, claim), _numeric(threshold.measure, claim)))
        return
    _require(len(facts) == 3, "A UC03 threshold requires both ROAS facts and the low-ratio multiplier.")
    after, reported, threshold = facts
    _require(
        after.scope.intent == "UC03" and (condition or claim.relation == "lt")
        and (after.metric, reported.metric, threshold.kind) == ("reconciled_roas", "reported_roas", "low_ratio")
        and after.kind == reported.kind == "metric_value" and after.subject == reported.subject
        and after.periods == reported.periods == threshold.periods,
        "UC03 threshold requires both ROAS measures for the same campaign and period.", "invalid_scope",
    )
    after_spend, reported_spend = _numeric(after.denominator, claim), _numeric(reported.denominator, claim)
    _require(after_spend == reported_spend and after_spend > 0, "UC03 requires the same positive spend.")
    actual = _OPERATORS[claim.relation](
        _numeric(after.numerator, claim), _numeric(reported.numerator, claim) * _numeric(threshold.measure, claim),
    )
    _predicate(claim, actual)


def _change_share(claim, facts, known):
    _require(len(facts) == 2 and claim.relation == "share" and not claim.allow_imputed,
             "Directional change share requires observed data and a verified denominator.")
    member, total = facts
    _require(
        member.scope.intent == "compare_period" and member.kind == "difference" and member.subject_kind == "campaign"
        and total.kind == "directional_change_total" and total.subject_kind == "population"
        and total.subject in {"increases", "decreases"} and member.metric == total.metric
        and member.unit == total.unit == "VND" and member.periods == total.periods,
        "Change share operands must match the approved metric and periods.", "invalid_scope",
    )
    sign = 1 if total.subject == "increases" else -1
    a, b = sign * _numeric(member.measure, claim), _numeric(total.measure, claim)
    group = [f for f in known.values() if f.metric == member.metric
             and f.kind in {"base_value", "target_value", "difference"}]
    changes = [sign * _numeric(f.measure, claim) for f in group if f.kind == "difference"]
    _require(
        len(group) == 3 * len(changes) and all(f.measure.state == "observed" for f in group)
        and a > 0 and b > 0 and b == sum(value for value in changes if value > 0),
        "Change share requires a complete observed population in the specified direction.", "undefined_value",
    )
    _result(claim, (a / b).quantize(_SHARE_QUANTUM, rounding=ROUND_HALF_UP), member.metric, "ratio")


def _threshold_relation(claim, facts, _):
    _require(len(facts) == 2 and claim.relation in {"lt", "eq", "gt"} and not claim.allow_imputed,
             "Boundary comparison requires observed data and an ordered relation.")
    member, threshold = facts
    _require(
        member.scope.intent == "filter_metric" and member.kind in {"metric_value", "excluded_value"}
        and threshold.kind == "filter_threshold" and member.metric == threshold.metric
        and member.periods == threshold.periods and member.unit == threshold.unit,
        "Boundary comparison must use the approved metric, period and threshold.", "invalid_scope",
    )
    _predicate(claim, _OPERATORS[claim.relation](_numeric(member.measure, claim), _numeric(threshold.measure, claim)))


def _uc03_condition(claim, facts, known):
    _require(claim.relation in {"lt", "eq", "gt"} and not claim.allow_imputed,
             "Explaining a UC03 condition requires observed data and an ordered relation.")
    _threshold(claim, facts, known)


def _ranking(claim, facts, known):
    _require(len(facts) == 2 and claim.relation == "ordered_before", "Ranking requires two ordered positions.")
    first, second = facts
    _require(
        first.scope.intent == "rank_metric" and first.kind == second.kind == "rank"
        and first.metric == second.metric and first.periods == second.periods and first.subject != second.subject,
        "Ranking positions must come from the same ranking.", "invalid_scope",
    )
    measures = {
        f.subject: f.measure for f in known.values() if f.kind == "metric_value"
        and f.metric == first.metric and f.periods == first.periods
    }
    a, b = _numeric(measures.get(first.subject), claim), _numeric(measures.get(second.subject), claim)
    if first.scope.rank_direction == "desc":
        a, b = -a, -b
    correct_order = (a, first.subject) < (b, second.subject)
    correct_position = _numeric(first.measure, claim) < _numeric(second.measure, claim)
    _predicate(claim, correct_order and correct_position)


def _series_periods(facts):
    first = facts[0]
    _require(
        first.scope.intent == "trend_analysis" and first.kind in {"metric_value", "total"}
        and all((f.subject, f.subject_kind, f.metric, f.unit, f.kind)
                == (first.subject, first.subject_kind, first.metric, first.unit, first.kind)
                and len(f.periods) == 1 for f in facts),
        "A trend must use one measure for one subject.", "invalid_scope",
    )
    periods = tuple(f.periods[0] for f in facts)
    return first.scope.periods, periods


def _trend(claim, facts, _):
    _require(len(facts) >= 2 and claim.relation in _OPERATORS, "Trend requires an ordered series and a comparison.")
    approved, periods = _series_periods(facts)
    start = approved.index(periods[0])
    _require(periods == approved[start:start + len(periods)],
             "Trend periods must be contiguous in approved chronological order.", "invalid_scope")
    values = [_numeric(f.measure, claim) for f in facts]
    compare = _OPERATORS[claim.relation]
    _predicate(claim, all(compare(after, before) for before, after in zip(values, values[1:])))


def _endpoint_change(claim, facts, _):
    _require(len(facts) == 2 and claim.relation == "difference", "Endpoint change requires two ordered endpoints.")
    approved, periods = _series_periods(facts)
    _require(approved.index(periods[0]) < approved.index(periods[1]), "Endpoints must be chronological.", "invalid_scope")
    before, after = facts
    _result(
        claim, _numeric(after.measure, claim) - _numeric(before.measure, claim), before.metric, before.unit,
        imputed=any(f.measure.state in _IMPUTED for f in facts),
    )


def _reversal(claim, facts, _):
    _require(len(facts) == 3 and claim.relation in {"peak", "trough"}, "A reversal requires three ordered observations.")
    approved, periods = _series_periods(facts)
    start = approved.index(periods[0])
    _require(periods == approved[start:start + 3], "A reversal requires consecutive approved periods.", "invalid_scope")
    before, middle, after = (_numeric(f.measure, claim) for f in facts)
    compare = gt if claim.relation == "peak" else lt
    _predicate(claim, compare(middle, before) and compare(middle, after))


def _roas_gap(claim, facts, _):
    _require(len(facts) == 2 and claim.relation == "difference", "ROAS gap requires reported minus reconciled.")
    reported, reconciled = facts
    _require(
        reported.scope.intent == "UC03"
        and (reported.metric, reconciled.metric) == ("reported_roas", "reconciled_roas")
        and reported.kind == reconciled.kind == "metric_value" and reported.unit == reconciled.unit == "ratio"
        and reported.subject_kind == reconciled.subject_kind == "campaign"
        and (reported.subject, reported.periods) == (reconciled.subject, reconciled.periods),
        "ROAS gap requires both metrics for the same campaign and period.", "invalid_scope",
    )
    spend = _numeric(reported.denominator, claim)
    _require(
        spend > 0 and spend == _numeric(reconciled.denominator, claim),
        "ROAS gap requires the same positive spend denominator.", "undefined_value",
    )
    _result(
        claim, _numeric(reported.measure, claim) - _numeric(reconciled.measure, claim), "roas_gap", "ratio",
        imputed=any(f.measure.state in _IMPUTED for f in facts),
    )


def _assertion(claim, facts, _):
    _require(len(facts) == 1 and claim.relation == "asserts", "Assertion requires exactly one verified fact.")
    (fact,) = facts
    _require(claim.result_metric is None and claim.result_unit is None, "Assertion uses its operand's metric and unit.")
    if fact.unit == "boolean":
        _require(claim.expected is None and claim.expected_decision == fact.decision, "The asserted flag differs.")
    else:
        _require(claim.expected_decision is None and claim.expected == fact.measure, "The asserted value or data status differs.")
        _require(fact.measure.state not in _IMPUTED or claim.allow_imputed, "Imputed values require explicit opt-in.")


_CHECKS = {
    "assertion": _assertion, "comparison": _comparison, "difference": _difference, "ratio": _ratio_claim,
    "contribution_share": _contribution_share, "threshold": _threshold, "ranking": _ranking, "trend": _trend,
    "endpoint_change": _endpoint_change, "roas_gap": _roas_gap, "reversal": _reversal,
    "threshold_relation": _threshold_relation, "uc03_condition": _uc03_condition, "change_share": _change_share,
}


def validate_claims(
    claims: Sequence[AnalyticalClaim], *, plan: QueryPlan, evidence: EvidenceBundle,
) -> tuple[ClaimValidationResult, ...]:
    """Rebuild trusted facts once and validate each claim. Does not change report content."""
    try:
        verified = build_analytical_facts(plan, evidence)
    except (AnalyticalEvidenceError, DecimalException, OverflowError):
        return tuple(
            ClaimValidationResult(claim.claim_id, False, "invalid_evidence", "Cannot build trusted analytical facts.")
            for claim in claims
        )
    known = {fact.fact_id: fact for fact in verified.facts}
    outcomes = []
    for original in claims:
        try:
            claim = AnalyticalClaim.model_validate(original.model_dump())
            _require(claim.evidence_id == verified.evidence_id, "Claim is not bound to this evidence.", "invalid_scope")
            _require(claim.operation in _CHECKS and len(claim.operands) == len(claim.fact_ids),
                     "Claim must declare a supported operation and each operand.")
            _require(claim.ratio_inputs is None or claim.operation == "ratio", "Ratio inputs are only valid for ratios.")
            facts = tuple(known.get(key) for key in claim.fact_ids)
            _require(all(fact is not None for fact in facts), "Referenced fact is not supported by this evidence.",
                     "invalid_provenance")
            for fact, operand in zip(facts, claim.operands, strict=True):
                _operand_shape(fact, operand)
            _CHECKS[claim.operation](claim, facts, known)
        except _RejectedError as exc:
            outcomes.append(ClaimValidationResult(original.claim_id, False, exc.code, str(exc)))
        except (ValidationError, DecimalException, OverflowError):
            outcomes.append(ClaimValidationResult(
                original.claim_id, False, "invalid_claim", "Invalid claim structure or numerical operation.",
            ))
        else:
            outcomes.append(ClaimValidationResult(original.claim_id, True))
    return tuple(outcomes)


def validate_claim(claim: AnalyticalClaim, *, plan: QueryPlan, evidence: EvidenceBundle) -> ClaimValidationResult:
    return validate_claims((claim,), plan=plan, evidence=evidence)[0]
