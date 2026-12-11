"""Structured claim validation against independently grounded artifacts."""

from decimal import Decimal

import pytest
from pydantic import ValidationError

from src.services.analytical_facts import build_analytical_facts
from src.services.analytical_schema import AnalyticalClaim, ClaimOperand, ClaimRatioInputs, FactValue
from src.services.claim_validation import validate_claim, validate_claims
from tests.test_services.test_analytical_facts import _fact, _plan, _report, _source
from tests.test_services.test_metric_evidence import make_plan
from tests.test_services.test_trend_report import trend_plan


def _claim(output, operation, relation, *facts, **kwargs):
    return AnalyticalClaim(
        claim_id="claim-1", operation=operation, relation=relation, evidence_id=output.evidence_id,
        fact_ids=tuple(f.fact_id for f in facts), operands=tuple(
            ClaimOperand.model_validate(f.model_dump(include=set(ClaimOperand.model_fields))) for f in facts
        ), **kwargs,
    )


def _amount(value, state="observed"):
    return FactValue(value=Decimal(value) if value is not None else None, state=state)


def _two_campaigns(case, *, equal_spend=False):
    plan = _plan(case)
    return _report(plan, [_source(plan.queries[0], [
        ["2026-10", "a", "A", "facebook", 100, 650],
        ["2026-10", "b", "B", "google", 100 if equal_spend else 50, 200],
    ])])


def _replace_operand(claim, index, **changes):
    values = list(claim.operands)
    values[index] = values[index].model_copy(update=changes)
    return claim.model_copy(update={"operands": tuple(values)})


def test_query_metric_validates_comparison_ratio_and_contribution_share():
    plan, draft = _two_campaigns("query_metric")
    out = build_analytical_facts(plan, draft.evidence)
    a = _fact(out, "metric_value", metric="ad_spend", subject="a")
    b = _fact(out, "metric_value", metric="ad_spend", subject="b")
    revenue = _fact(out, "metric_value", metric="attributed_revenue", subject="a")
    total = _fact(out, "total", metric="ad_spend")
    comparison = _claim(out, "comparison", "gt", a, b)
    ratio = _claim(out, "ratio", "ratio", revenue, a, result_metric="reported_roas", result_unit="ratio", expected=_amount("6.50"))
    share = _claim(out, "contribution_share", "share", a, total, result_metric="ad_spend", result_unit="ratio",
                   expected=_amount("0.666667"))
    wrong_share = _claim(out, "contribution_share", "share", a, b, result_metric="ad_spend", result_unit="ratio",
                         expected=_amount("2"))
    reversed_comparison = _claim(out, "comparison", "gt", b, a)
    bad_rounding = share.model_copy(update={"expected": _amount("0.666666")})
    results = validate_claims(
        [comparison, ratio, share, wrong_share, reversed_comparison, bad_rounding], plan=plan, evidence=draft.evidence,
    )
    assert [result.passed for result in results] == [True, True, True, False, False, False]
    assert results[3].code == "invalid_scope"


def test_correct_ratio_with_equal_denominator_for_wrong_subject_fails():
    plan, draft = _two_campaigns("query_metric", equal_spend=True)
    out = build_analytical_facts(plan, draft.evidence)
    revenue = _fact(out, "metric_value", metric="attributed_revenue", subject="a")
    right_spend = _fact(out, "metric_value", metric="ad_spend", subject="a")
    wrong_spend = _fact(out, "metric_value", metric="ad_spend", subject="b")
    assert wrong_spend.measure == right_spend.measure
    result = {"result_metric": "reported_roas", "result_unit": "ratio", "expected": _amount("6.5")}
    assert validate_claim(_claim(out, "ratio", "ratio", revenue, right_spend, **result), plan=plan,
                          evidence=draft.evidence).passed
    assert validate_claim(_claim(out, "ratio", "ratio", revenue, wrong_spend, **result), plan=plan,
                          evidence=draft.evidence).code == "invalid_scope"


def test_claim_checks_binding_and_required_provenance_even_with_right_figures():
    plan, draft = _report(_plan("compare_period"))
    out = build_analytical_facts(plan, draft.evidence)
    before, after = (_fact(out, kind) for kind in ("base_value", "target_value"))
    claim = _claim(out, "comparison", "eq", after, before)
    assert validate_claim(claim, plan=plan, evidence=draft.evidence).passed
    for changes in ({"subject": "wrong"}, {"metric": "attributed_revenue"}, {"unit": "ratio"}, {"periods": ("2026-11",)}):
        assert validate_claim(_replace_operand(claim, 0, **changes), plan=plan,
                              evidence=draft.evidence).code == "invalid_scope"
    foreign_ref = _replace_operand(claim, 0, provenance=before.provenance)
    assert validate_claim(foreign_ref, plan=plan, evidence=draft.evidence).code == "invalid_provenance"
    with pytest.raises(ValidationError):
        ClaimOperand.model_validate({**claim.operands[0].model_dump(), "provenance": []})
    unbound = claim.model_copy(update={"evidence_id": "previous-snapshot"})
    assert validate_claim(unbound, plan=plan, evidence=draft.evidence).code == "invalid_scope"


@pytest.mark.parametrize("case,metric,unit", [
    ("compare_period", "ad_spend", "VND"), ("compare_period_two_domains", "reconciled_roas", "ratio"),
])
def test_compare_period_difference_uses_target_minus_base_even_if_values_are_equal(case, metric, unit):
    plan, draft = _report(_plan(case))
    out = build_analytical_facts(plan, draft.evidence)
    before, after = (_fact(out, kind) for kind in ("base_value", "target_value"))
    result = {"result_metric": metric, "result_unit": unit, "expected": _amount("0")}
    valid = _claim(out, "difference", "difference", after, before, **result)
    invalid = _claim(out, "difference", "difference", before, after, **result)
    verdicts = validate_claims([valid, invalid], plan=plan, evidence=draft.evidence)
    assert verdicts[0].passed and verdicts[1].code == "invalid_scope"


def test_rank_order_uses_population_and_tie_break():
    plan, draft = _two_campaigns("rank_metric", equal_spend=True)
    out = build_analytical_facts(plan, draft.evidence)
    a, b = (_fact(out, "rank", subject=key) for key in ("a", "b"))
    valid = _claim(out, "ranking", "ordered_before", a, b)
    invalid = _claim(out, "ranking", "ordered_before", b, a)
    verdicts = validate_claims([valid, invalid], plan=plan, evidence=draft.evidence)
    assert [r.passed for r in verdicts] == [True, False]


def test_filter_inclusive_boundary_is_valid_only_for_approved_operator():
    plan, draft = _report(_plan("filter_metric"))
    out = build_analytical_facts(plan, draft.evidence)
    row, threshold = (_fact(out, kind) for kind in ("metric_value", "filter_threshold"))
    valid = _claim(out, "threshold", "gte", row, threshold)
    invalid = _claim(out, "threshold", "gt", row, threshold)
    assert [r.passed for r in validate_claims([valid, invalid], plan=plan, evidence=draft.evidence)] == [True, False]


def test_trend_requires_contiguous_periods_and_checks_every_transition():
    plan = trend_plan("ad_spend")
    plan, draft = _report(plan, [
        _source(query, [[query.period, "a", "A", "google", spend, 2]])
        for query, spend in zip(plan.queries, (100, 50, 200), strict=True)
    ])
    out = build_analytical_facts(plan, draft.evidence)
    a, b, c = sorted((f for f in out.facts if f.kind == "total"), key=lambda fact: fact.periods)
    claims = [
        _claim(out, "trend", "gt", b, c), _claim(out, "trend", "gt", a, b, c),
        _claim(out, "trend", "gt", a, c), _claim(out, "trend", "lt", c, b),
    ]
    assert [r.passed for r in validate_claims(claims, plan=plan, evidence=draft.evidence)] == [True, False, False, False]


def test_uc03_checks_median_and_multiplier_against_same_campaign_operands():
    plan, draft = _report(_plan("UC03"))
    out = build_analytical_facts(plan, draft.evidence)
    reported = _fact(out, "metric_value", metric="reported_roas")
    reconciled = _fact(out, "metric_value", metric="reconciled_roas")
    multiplier = _fact(out, "low_ratio")
    median = _fact(out, "median")
    flag = _fact(out, "uc03_flag")
    claims = [
        _claim(out, "threshold", "gte", reported, median),
        _claim(out, "threshold", "lt", reconciled, reported, multiplier),
        _claim(out, "threshold", "lt", reported, reconciled, multiplier),
        _claim(out, "assertion", "asserts", flag, expected_decision=True),
        _claim(out, "assertion", "asserts", flag, expected_decision=False),
    ]
    outcomes = validate_claims(claims, plan=plan, evidence=draft.evidence)
    assert [r.passed for r in outcomes] == [True, True, False, True, False]


def test_ratio_rejects_zero_spend_and_distinguishes_observed_and_imputed_zero():
    plan = make_plan("reconciled_roas")
    mkt, sales = plan.queries
    plan, draft = _report(plan, [
        _source(mkt, [
            ["2026-10", "imputed", "A", "tiktok", 100, 10],
            ["2026-10", "observed", "B", "tiktok", 100, 10],
            ["2026-10", "undefined", "C", "tiktok", 0, 10],
        ]),
        _source(sales, [["2026-10", "observed", 0], ["2026-10", "undefined", 0]]),
    ])
    out = build_analytical_facts(plan, draft.evidence)
    a, b, c = (_fact(out, "metric_value", subject=key) for key in ("imputed", "observed", "undefined"))
    result = {"result_metric": "reconciled_roas", "result_unit": "ratio"}

    def ratio(fact, *, expected, allow_imputed=False):
        return _claim(
            out, "ratio", "ratio", fact, expected=expected, allow_imputed=allow_imputed, **result,
            ratio_inputs=ClaimRatioInputs(numerator_metric="reconciled_revenue", denominator_metric="ad_spend",
                                          numerator=fact.numerator, denominator=fact.denominator),
        )

    claims = [
        ratio(a, expected=_amount("0")), ratio(a, expected=_amount("0", "includes_imputation"), allow_imputed=True),
        ratio(b, expected=_amount("0")), ratio(c, expected=_amount("0")),
        _claim(out, "assertion", "asserts", c, expected=_amount(None, "undefined")),
        _claim(out, "assertion", "asserts", c, expected=_amount(None, "missing")),
    ]
    assert [r.passed for r in validate_claims(claims, plan=plan, evidence=draft.evidence)] == [
        False, True, True, False, True, False,
    ]


def test_missing_period_or_tampered_artifact_cannot_support_claim():
    plan = trend_plan("ad_spend")
    plan, draft = _report(plan, [
        _source(q, [[q.period, "a", "A", "google", 100, 0]] if q.period == "2026-08" else []) for q in plan.queries
    ])
    out = build_analytical_facts(plan, draft.evidence)
    a, b, _ = sorted((f for f in out.facts if f.kind == "total"), key=lambda fact: fact.periods)
    claim = _claim(out, "trend", "eq", a, b)
    assert validate_claim(claim, plan=plan, evidence=draft.evidence).code == "undefined_value"
    draft.evidence.trend_table.totals[0] = Decimal("10")
    assert validate_claim(claim, plan=plan, evidence=draft.evidence).code == "invalid_evidence"
