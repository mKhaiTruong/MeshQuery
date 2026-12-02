import pytest

from eval.run_planner_rag import compare_runs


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


def test_compare_refuses_mismatched_configuration():
    off = _artifact("off", {"a": "ready"})
    on = _artifact("on", {"a": "unsupported"})
    on["experiment"]["model"] = "other"
    with pytest.raises(ValueError, match="matching development experiments"):
        compare_runs(off, on)
