"""Offline fixture validation. No planner, SQL execution or LLM calls."""

import hashlib
import json
from collections import Counter
from decimal import Decimal

import pytest
from pydantic import ValidationError

from eval.gr06_catalog_synthesis import DEV_EXAMPLES
from eval.gr06_catalog_synthesis import run_case as run_catalog
from eval.gr06_held_out import DATASET, HeldOutCase, load_held_out, replay_held_out
from eval.gr06_insights import CASES as DEVELOPMENT_CASES
from eval.gr06_insights import MARKETING as DEVELOPMENT_MARKETING
from eval.gr06_insights import run_case as run_original
from src.services.analytical_facts import build_analytical_facts
from src.services.report_grounding import validate_report_artifacts
from src.services.verified_claim_catalog import build_verified_claim_catalog

CASES = load_held_out()


def test_frozen_dataset_balance_and_separation():
    blob = DATASET.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(blob).hexdigest() == "3809184d16d148b12f57b3caa55528f09da598c4fe5aebabefdb4d29e0541cdd"
    assert len(CASES) == len({case.id for case in CASES}) == len({case.question for case in CASES}) == 36
    assert Counter((case.intent, case.category) for case in CASES) == {
        (intent.value, category): count
        for intent, _, _ in DEVELOPMENT_CASES
        for category, count in (("opportunity", 2), ("edge", 2), ("insufficient_evidence", 1), ("abstention", 1))
    }
    few_shots = json.loads(DEV_EXAMPLES.read_text(encoding="utf-8"))
    dev_questions = {question for _, _, question in DEVELOPMENT_CASES} | {
        example["input"]["question"] for example in few_shots
    }
    dev_periods = set(DEVELOPMENT_MARKETING) | {
        period for example in few_shots for period in example["input"]["scope"]["periods"]
    }
    for case in CASES:
        assert case.question not in dev_questions
        assert {query.period for query in case.plan.queries}.isdisjoint(dev_periods)
        for raw in case.raw_evidence:
            assert all(row[raw.columns.index("campaign_id")].startswith(f"{case.id}-") for row in raw.rows)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.id)
async def test_same_held_out_report_replays_for_all_three_approaches(case):
    draft = replay_held_out(case)
    if case.intent == "compare_period" and len(case.plan.domains) == 2:
        assert draft.summary_text is None  # Existing develop baseline leaves it for Analyst.
    else:
        assert draft.summary_text
    assert validate_report_artifacts(case.plan, draft.evidence).passed
    catalog = build_verified_claim_catalog(case.plan, draft.evidence)
    baseline_input = await run_original(case.question, case.plan, draft)
    catalog_input = await run_catalog(case.question, case.plan, draft)
    assert baseline_input["baseline"] == draft.summary_text
    assert baseline_input["question"] == catalog_input["input"]["question"] == case.question
    assert baseline_input["calls"] == catalog_input["calls"] == 0
    assert set(catalog_input["input"]["verified_claims"]) == {claim.claim_id for claim in catalog.claims}
    assert catalog_input["evidence_id"] == catalog.evidence_id
    assert not {"expected", "category", "abstain"} & (baseline_input.keys() | catalog_input["input"].keys())


def test_reject_wrong_raw_period_or_nonapproved_plan():
    case = CASES[0].model_dump(mode="json")
    case["raw_evidence"][0]["rows"][0][0] = "2026-10"
    with pytest.raises(ValidationError, match="approved query period"):
        HeldOutCase.model_validate(case)
    case = CASES[0].model_dump(mode="json")
    case["plan"]["status"] = "awaiting_approval"
    with pytest.raises(ValidationError, match="must be approved"):
        HeldOutCase.model_validate(case)


def test_boundary_expectations_have_the_intended_evidence():
    selected = {case.id: case for case in CASES}
    q04 = selected["Q04"]
    facts = build_analytical_facts(q04.plan, replay_held_out(q04).evidence)
    assert {fact.subject: fact.measure.state for fact in facts.facts if fact.kind == "metric_value"} == {
        "Q04-a": "imputed_zero", "Q04-b": "observed", "Q04-c": "undefined",
    }
    f03 = replay_held_out(selected["F03"]).evidence.metric_table
    assert [(row.campaign_id, row.value) for row in f03.rows] == [("F03-a", Decimal("310000"))]
    for case_id, expected_flag in (("U03", False), ("U04", True)):
        evidence = replay_held_out(selected[case_id]).evidence
        row = next(row for row in evidence.rows if row.campaign_id == f"{case_id}-b")
        assert row.reported_roas == evidence.thresholds["2025-03"].reported_roas_median
        assert row.flagged is expected_flag
