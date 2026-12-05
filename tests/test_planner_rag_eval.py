import os

import pytest

from eval import run_planner_rag
from eval.run_planner_rag import benchmark_metrics, compare_runs


def _artifact(rag, statuses):
    return {
        "rag": rag,
        "split": "development",
        "experiment": {"model": "fixture"},
        "summary": {"latency": {}},
        "retrieval_ms": {},
        "context_bytes": {},
        "cases": [
            {
                "id": case_id,
                "expected_analysis": {"status": "unsupported"},
                "expected_plan": None,
                "planner": {"status": status},
                "builder": None,
                "errors": [],
            }
            for case_id, status in statuses.items()
        ],
    }


def test_compare_pairs_cases_by_id_and_scores_changes():
    off = _artifact("off", {"a": "ready", "b": "unsupported", "c": "unsupported"})
    on = _artifact("on", {"c": "unsupported", "b": "ready", "a": "unsupported"})
    result = compare_runs(off, on)
    assert result["counts"] == {"improved": 1, "regressed": 1, "unchanged": 1}
    assert result["cases"][0]["improved_fields"] == ["status"]
    assert result["outcome_counts"] == {
        "incorrect_to_correct": 1, "correct_to_incorrect": 1, "correct_to_correct": 1,
    }


def test_compare_refuses_reordered_held_out_cases():
    off = _artifact("off", {"a": "ready", "b": "unsupported"})
    on = _artifact("on", {"b": "unsupported", "a": "ready"})
    off["split"] = on["split"] = "held_out"
    with pytest.raises(ValueError, match="identical held-out case order"):
        compare_runs(off, on)


def test_compare_refuses_mismatched_configuration():
    off = _artifact("off", {"a": "ready"})
    on = _artifact("on", {"a": "unsupported"})
    on["experiment"]["model"] = "other"
    with pytest.raises(ValueError, match="matching split experiments"):
        compare_runs(off, on)


def test_compare_accepts_example_rag_pair_with_same_business_flag():
    baseline = _artifact("off", {"a": "ready"})
    candidate = _artifact("off", {"a": "unsupported"})
    baseline["configuration"], candidate["configuration"] = "EXP01", "EXP03"

    result = compare_runs(baseline, candidate)

    assert result["outcome_counts"] == {"incorrect_to_correct": 1}


@pytest.mark.parametrize(
    ("experiment", "business", "examples"),
    [("EXP01", "0", "0"), ("EXP02", "1", "0"), ("EXP03", "0", "1"), ("EXP04", "1", "1")],
)
async def test_benchmark_sets_and_restores_runtime_flags(monkeypatch, experiment, business, examples):
    monkeypatch.setenv("PLANNER_RAG_ENABLED", "original")
    monkeypatch.delenv("PLANNER_RAG_EXAMPLES", raising=False)

    async def run(config, split, flags):
        assert (config, split) == (experiment, "held_out")
        assert flags == {"PLANNER_RAG_ENABLED": business, "PLANNER_RAG_EXAMPLES": examples}
        assert all(os.environ[key] == value for key, value in flags.items())
        return {}

    monkeypatch.setattr(run_planner_rag, "_run_benchmark", run)
    report = await run_planner_rag.run_benchmark(experiment, "held_out")
    assert report["configuration_snapshot"]["flag_overrides"] == {
        "before": {"PLANNER_RAG_ENABLED": "original", "PLANNER_RAG_EXAMPLES": None},
        "applied": {"PLANNER_RAG_ENABLED": business, "PLANNER_RAG_EXAMPLES": examples},
    }

    assert os.environ["PLANNER_RAG_ENABLED"] == "original"
    assert "PLANNER_RAG_EXAMPLES" not in os.environ


async def test_default_benchmark_inherits_runtime_flags(monkeypatch):
    monkeypatch.setenv("PLANNER_RAG_ENABLED", "1")
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "0")

    async def run(config, split, flags):
        assert (config, split, flags) == ("RUNTIME", "development", {})
        return {}

    monkeypatch.setattr(run_planner_rag, "_run_benchmark", run)
    snapshot = (await run_planner_rag.run_benchmark())["configuration_snapshot"]
    assert snapshot["flags"]["PLANNER_RAG_ENABLED"] == "1"
    assert snapshot["flags"]["PLANNER_RAG_EXAMPLES"] == "0"
    assert snapshot["flag_overrides"] == {}


def test_technical_failure_scores_zero_without_reducing_denominators():
    analysis = {
        "status": "ready",
        "intent": "UC03",
        "metrics": ["reconciled_roas"],
        "domains": ["marketing", "sales"],
        "filters": {"grain": "month"},
    }
    row = {
        "expected_analysis": analysis,
        "expected_status": "ready",
        "expected_plan": {"operations": ["query_metric"]},
        "classifier": analysis,
        "planner": None,
        "builder": None,
        "errors": ["PlannerError"],
        "query_validator": {"checks": []},
    }

    metrics = benchmark_metrics([row])

    assert metrics["overall"]["pass"] == {"hits": 0, "total": 1, "rate": 0.0}
    assert metrics["builder"]["plan_exact_match"]["total"] == 1
    assert all(score == {"hits": 0, "total": 1, "rate": 0.0} for score in metrics["classifier"].values())
