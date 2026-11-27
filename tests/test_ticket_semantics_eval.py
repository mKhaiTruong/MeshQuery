from collections import Counter

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from eval.run_ticket_semantics import DATASET, load_cases, run_case, run_suite, summarize
from src.agents import planner


def test_frozen_dataset_coverage():
    cases = load_cases(DATASET)
    assert Counter(case["category"] for case in cases) == {
        "standard": 10, "paraphrase": 15, "business": 10, "ambiguous": 5, "negative": 10,
    }
    assert Counter(case["split"] for case in cases) == {"development": 24, "held_out": 26}
    for split in ("development", "held_out"):
        ready = [case for case in cases if case["split"] == split and case["expected_status"] == "ready"]
        assert {case["expected_analysis"]["intent"] for case in ready} == {"UC03", "compare_period"}
        assert any(case["expected_plan"]["params"]["channels"] for case in ready)
        assert any(case["expected_plan"]["params"]["exclude_channels"] for case in ready)


@pytest.mark.asyncio
async def test_mock_suite_runs_without_provider(monkeypatch):
    def unexpected_provider(*args, **kwargs):
        pytest.fail("Mock run invoked a live provider")

    monkeypatch.setattr(planner, "get_llm", unexpected_provider)
    report = await run_suite(load_cases(DATASET), "mock")
    rows = {row["id"]: row for row in report["cases"]}
    assert len(rows) == 50
    assert not any(row["errors"] for row in rows.values())
    recovered = rows["AR02_19"]
    assert recovered["classifier"]["status"] == "unsupported"
    assert recovered["planner"]["status"] == "ready"
    assert recovered["builder"]["plan"] == recovered["expected_plan"]
    refused = rows["AR02_43"]
    assert refused["planner"]["status"] == "ready"
    assert refused["builder"]["status"] == "unsupported"
    assert refused["builder"]["binding_count"] == 0
    assert all(row["builder"]["plan"] is None for row in rows.values() if row["expected_status"] != "ready")


@pytest.mark.asyncio
async def test_live_path_observes_retry_with_injected_transport(monkeypatch):
    case = load_cases(DATASET)[0]
    messages = iter(["{invalid", '{"status":"unsupported"}'])

    monkeypatch.setattr(
        planner, "get_llm", lambda *args, **kwargs: RunnableLambda(lambda _, **bound: AIMessage(content=next(messages)))
    )
    monkeypatch.setattr(planner.llm_budget, "consume", lambda: None)
    row = await run_case(case, "live")
    assert row["classifier_responses"][0] is None
    assert row["classifier_attempts"] == 2
    assert row["classifier"]["status"] == "unsupported"
    assert row["planner_validation_errors"] == ["json_invalid"]
    assert row["builder"]["status"] == "unsupported"
    summary = summarize([row])
    assert summary["builder"]["false_rejection_rate"]["hits"] == 1
    assert summary["builder"]["plan_exact_match"]["hits"] == 0
    assert summary["builder"]["false_acceptance_rate"]["rate"] is None


@pytest.mark.asyncio
async def test_invalid_mode_cannot_fall_through_to_live():
    with pytest.raises(ValueError, match="Mode must be mock or live"):
        await run_case(load_cases(DATASET)[0], "typo")
