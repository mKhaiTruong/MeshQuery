"""Verified catalog coverage and relation regression tests."""

from decimal import Decimal

import pytest

from eval.gr07_catalog_coverage import cases, measure, replay
from src.services.analytical_facts import build_analytical_facts
from src.services.analytical_schema import ClaimOperand
from src.services.claim_validation import validate_claim, validate_claims
from src.services.verified_claim_catalog import build_verified_claim_catalog


def test_independent_coverage_across_all_intents():
    results = measure()
    assert len(results) == 12
    assert all(row["coverage"] == "full" and row["size"] <= 16 for row in results)


def _case(case_id):
    return replay(next(case for case in cases() if case["id"] == case_id))


def test_change_share_rejects_different_direction_denominator():
    plan, draft = _case("CX1")
    catalog = build_verified_claim_catalog(plan, draft.evidence)
    share = next(c for c in catalog.claims if c.operation == "change_share")
    assert share.expected.value == Decimal("0.75")
    facts = build_analytical_facts(plan, draft.evidence).facts
    wrong = next(f for f in facts if f.kind == "directional_change_total" and f.subject == "decreases")
    as_operand = ClaimOperand.model_validate(wrong.model_dump(include=set(ClaimOperand.model_fields)))
    altered = share.model_copy(update={
        "fact_ids": (share.fact_ids[0], wrong.fact_id), "operands": (share.operands[0], as_operand),
    })
    assert not validate_claim(altered, plan=plan, evidence=draft.evidence).passed


def test_uc03_exact_boundary_fails_strict_low_condition_and_keeps_final_flag_separate():
    plan, draft = _case("UX1")
    catalog = build_verified_claim_catalog(plan, draft.evidence)
    exact = next(c for c in catalog.claims if c.operation == "uc03_condition"
                 and c.operands[0].subject == "sage" and len(c.operands) == 3)
    assert exact.relation == "eq"
    assert any(c.expected_decision is False and c.operands[0].subject == "sage" for c in catalog.claims)
    strict = exact.model_copy(update={"relation": "lt"})
    assert not validate_claim(strict, plan=plan, evidence=draft.evidence).passed


def test_boundary_claim_for_excluded_row_is_verified_without_adding_to_table():
    plan, draft = _case("FX1")
    catalog = build_verified_claim_catalog(plan, draft.evidence)
    boundary = next(c for c in catalog.claims if c.operation == "threshold_relation" and c.relation == "eq")
    assert boundary.operands[0].subject == "dune"
    assert boundary.operands[0].kind == "excluded_value"
    assert "dune" not in {row.campaign_id for row in draft.evidence.metric_table.rows}
    altered = boundary.model_copy(update={"relation": "gt"})
    assert not validate_claim(altered, plan=plan, evidence=draft.evidence).passed


@pytest.mark.parametrize("case_id", ["RX1", "FX1", "UX2"])
def test_budget_and_verification_apply_to_all_emitted_claims(case_id):
    plan, draft = _case(case_id)
    catalog = build_verified_claim_catalog(plan, draft.evidence)
    capped = build_verified_claim_catalog(plan, draft.evidence, limit=2)
    assert len(capped.claims) == 2
    assert capped.claims == catalog.claims[:2]
    assert all(v.passed for v in validate_claims(catalog.claims, plan=plan, evidence=draft.evidence))
