"""Verify catalog coverage, bounds, and the new GR05 relationships."""

from decimal import Decimal

import pytest

from eval.gr06_insights import CASES, replay_case
from src.services.analytical_facts import AnalyticalEvidenceError
from src.services.claim_validation import validate_claim, validate_claims
from src.services.verified_claim_catalog import build_verified_claim_catalog

EXPECTED = {
    "query_metric": {"contribution_share", "difference"},
    "compare_period": {"difference", "assertion"},
    "rank_metric": {"ranking", "difference"},
    "filter_metric": {"threshold", "assertion"},
    "trend_analysis": {"endpoint_change", "reversal", "assertion"},
    "UC03": {"roas_gap", "threshold", "assertion"},
}


@pytest.mark.parametrize(("intent", "metrics", "_question"), CASES)
def test_catalog_for_each_intent(intent, metrics, _question):
    plan, draft = replay_case(intent, metrics)
    kwargs = {"plan": plan, "evidence": draft.evidence}
    catalog = build_verified_claim_catalog(**kwargs)
    claims = catalog.claims
    assert EXPECTED[intent.value] <= {claim.operation for claim in claims}
    assert len(set(claim.claim_id for claim in claims)) == len(claims) <= 16
    assert all(verdict.passed for verdict in validate_claims(claims, **kwargs))
    assert {fact.fact_id for fact in catalog.facts} == {ref for claim in claims for ref in claim.fact_ids}
    assert build_verified_claim_catalog(**kwargs) == catalog
    assert build_verified_claim_catalog(**kwargs, limit=1).claims == claims[:1]


def test_query_share_uses_complete_population_and_separate_metric_totals():
    plan, draft = replay_case(*CASES[0][:2])
    catalog = build_verified_claim_catalog(plan, draft.evidence)
    shares = [claim for claim in catalog.claims if claim.operation == "contribution_share"]
    alpha = next(c for c in shares if c.operands[0].subject == "alpha" and c.result_metric == "ad_spend")
    assert alpha.expected.value == Decimal("0.566038")
    revenue = next(c for c in shares if c.operands[0].subject == "alpha" and c.result_metric == "attributed_revenue")
    assert revenue.expected.value == Decimal("0.272727")
    assert alpha.operands[1].subject == "all_campaigns"
    wrong_share = alpha.model_copy(update={"expected": alpha.expected.model_copy(update={"value": Decimal("0.6")})})
    assert not validate_claim(wrong_share, plan=plan, evidence=draft.evidence).passed


def test_new_relationships_reject_reversed_periods_wrong_subjects_and_missing_provenance():
    for case, operation in ((CASES[4], "endpoint_change"), (CASES[5], "roas_gap")):
        plan, draft = replay_case(*case[:2])
        catalog = build_verified_claim_catalog(plan, draft.evidence)
        original = next(claim for claim in catalog.claims if claim.operation == operation)
        reversed_claim = original.model_copy(update={
            "fact_ids": original.fact_ids[::-1], "operands": original.operands[::-1],
        })
        wrong_subject = original.model_copy(update={
            "operands": (original.operands[0].model_copy(update={"subject": "fake"}), original.operands[1]),
        })
        no_source = original.model_copy(update={
            "operands": (original.operands[0].model_copy(update={"provenance": ()}), original.operands[1]),
        })
        outcomes = validate_claims((original, reversed_claim, wrong_subject, no_source), plan=plan, evidence=draft.evidence)
        assert [outcome.passed for outcome in outcomes] == [True, False, False, False]


def test_uc03_does_not_turn_missing_sales_into_observed_gap():
    plan, draft = replay_case(*CASES[5][:2])
    catalog = build_verified_claim_catalog(plan, draft.evidence)
    assert not any(c.operation == "roas_gap" and c.operands[0].subject == "delta" for c in catalog.claims)
    assert any(
        c.operation == "assertion" and c.operands[0].subject == "delta"
        and c.expected is not None and c.expected.state == "imputed_zero"
        for c in catalog.claims
    )


def test_reversal_rejects_wrong_direction_and_endpoint_claim_stays_distinct():
    plan, draft = replay_case(*CASES[4][:2])
    catalog = build_verified_claim_catalog(plan, draft.evidence)
    peak = next(c for c in catalog.claims if c.operation == "reversal" and c.operands[0].kind == "total")
    endpoint = next(c for c in catalog.claims if c.operation == "endpoint_change" and c.operands[0].kind == "total")
    assert peak.relation == "peak"
    assert endpoint.expected.value == Decimal("-0.32")
    assert not validate_claim(peak.model_copy(update={"relation": "trough"}), plan=plan, evidence=draft.evidence).passed


def test_catalog_size_is_bounded_for_large_campaign_population(monkeypatch):
    from eval.gr06_insights import MARKETING

    monkeypatch.setitem(
        MARKETING, "2026-10",
        [(f"campaign_{i:04}", 100 + i, 2000 - i) for i in range(1_000)],
    )
    plan, draft = replay_case(*CASES[0][:2])
    catalog = build_verified_claim_catalog(plan, draft.evidence)
    assert len(catalog.claims) == 10
    assert len(catalog.facts) <= 12


def test_catalog_rejects_tampered_artifact_even_when_raw_evidence_is_unchanged():
    plan, draft = replay_case(*CASES[0][:2])
    evidence = draft.evidence
    table = evidence.metric_table
    wrong_row = table.rows[0].model_copy(update={"value": Decimal("1")})
    tampered = evidence.model_copy(update={"metric_table": table.model_copy(update={"rows": [wrong_row, *table.rows[1:]]})})
    with pytest.raises(AnalyticalEvidenceError):
        build_verified_claim_catalog(plan, tampered)
