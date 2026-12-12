"""AR11 structure, leakage boundaries and offline handoff checks, never model accuracy."""

import copy
import json
import re
import unicodedata
from collections import Counter

import pytest
import yaml

from eval import run_planner_unseen as unseen
from eval.run_ticket_semantics import DATASET as OLD_DATASET
from eval.run_ticket_semantics import load_cases
from src.agents import planner
from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.example_retriever import EXAMPLES_PATH
from src.agents.query_registry import DOMAIN_REGISTRY, PlannerIntent


def normalise(text):
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFC", text).casefold()))


@pytest.fixture
def cases():
    return load_cases(unseen.DATASET)


@pytest.fixture
def no_provider(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("AR11 offline checks must not request a live provider")

    monkeypatch.setattr(planner, "get_llm", forbidden)
    monkeypatch.setattr("src.agents.example_retriever.default_embedder", forbidden)


def test_dataset_covers_six_current_intents_and_nonready_outcomes(cases):
    assert 20 <= len(cases) <= 30
    assert all(case["split"] == "held_out" and case["id"].startswith("AR11_") for case in cases)
    assert Counter(case["expected_status"] for case in cases) == {
        "ready": 18, "needs_clarification": 6, "unsupported": 6,
    }
    intents = Counter(case["expected_analysis"]["intent"] for case in cases if case["expected_status"] == "ready")
    assert set(intents) == {intent.value for intent in PlannerIntent}
    assert set(intents.values()) == {3}
    assert all(case["label_reason"].strip() for case in cases)
    assert all(case["expected_plan"] is None for case in cases if case["expected_status"] != "ready")


def test_questions_are_distinct_from_old_dataset_examples_knowledge_and_prompt(cases):
    questions = [normalise(case["ticket"]["question"]) for case in cases]
    assert len(questions) == len(set(questions))
    old_questions = {normalise(case["ticket"]["question"]) for case in load_cases(OLD_DATASET)}
    bank = yaml.safe_load(EXAMPLES_PATH.read_text(encoding="utf-8"))
    old_questions.update(normalise(item["question"]) for item in bank["examples"])
    capability = yaml.safe_load((unseen.ROOT / "eval/datasets/capability_planner_int021.yaml").read_text(encoding="utf-8"))
    old_questions.update(normalise(item["question"]) for item in capability["cases"])
    assert not old_questions.intersection(questions)
    corpus = [*unseen.ROOT.glob("catalog/knowledge/*.yaml"), *unseen.ROOT.glob("prompts/*.md")]
    for path in corpus:
        text = normalise(path.read_text(encoding="utf-8"))
        assert not any(question in text for question in questions), f"AR11 leaked into {path}"
    # ID references would also leak labels even when question text was rewritten.
    for path in [EXAMPLES_PATH, *corpus]:
        assert "AR11_" not in path.read_text(encoding="utf-8"), path


def test_expected_plans_follow_current_contract_without_model_calls(cases, no_provider):
    result = unseen.validate_labels(cases)
    assert result["mode"] == "label_validation_only_not_model_accuracy"
    assert result["provider_calls"] == 0
    assert result["cases"] == 30


def test_plan_validator_catches_an_incorrect_ranking_snapshot(cases, no_provider):
    wrong = copy.deepcopy(next(case for case in cases if case["id"] == "AR11_10"))
    wrong["expected_plan"]["operations"][-1]["args"]["direction"] = "asc"
    with pytest.raises(ValueError, match="Expected plan incompatible"):
        unseen.validate_labels([wrong])


def test_plan_validator_catches_status_inconsistent_with_analysis(cases, no_provider):
    wrong = copy.deepcopy(cases[-1])
    wrong["expected_status"] = "ready"
    with pytest.raises(ValueError, match="Label status incompatible"):
        unseen.validate_labels([wrong])


def test_label_checks_are_default_cli_and_write_hashed_evidence(tmp_path, no_provider):
    output = tmp_path / "offline_check.json"
    assert unseen.main(["--output", str(output)]) == 0
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["provider_calls"] == 0
    assert len(result["dataset_sha256"]) == 64
    assert "summary" not in result  # validation is never presented as live model accuracy


def test_live_requires_an_explicit_evidence_destination(no_provider):
    with pytest.raises(SystemExit) as exc:
        unseen.main(["--live"])
    assert exc.value.code == 2


def test_cli_cannot_overwrite_the_dataset(no_provider):
    with pytest.raises(SystemExit) as exc:
        unseen.main(["--output", str(unseen.DATASET)])
    assert exc.value.code == 2


@pytest.mark.asyncio
async def test_live_adapter_passes_manager_scope_to_existing_pipeline(cases, monkeypatch):
    calls = []

    async def fake_case(case, mode, *, knowledge_scope):
        calls.append((case["id"], mode, knowledge_scope))
        return {"id": case["id"], "errors": []}

    monkeypatch.setattr(unseen, "run_case", fake_case)
    monkeypatch.setattr(unseen, "summarize", lambda rows: {"cases": len(rows)})
    monkeypatch.setenv("PLANNER_RAG_ENABLED", "1")
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "1")
    report = await unseen.run_live(cases[:2])
    assert len(calls) == 2
    assert all(mode == "live" and scope == RetrievalScope("manager", DOMAIN_REGISTRY) for _, mode, scope in calls)
    assert report["scope"] == {"role": "manager", "knowledge_domains": ["marketing", "sales"]}
    assert all(report["rag"].values())
