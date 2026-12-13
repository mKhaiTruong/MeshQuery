import json
import sys
from collections import Counter
from types import SimpleNamespace

import pytest
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from eval import run_ticket_semantics
from eval.run_ticket_semantics import DATASET, load_cases, run_case, run_suite, summarize
from src.agents import planner
from src.api import routes
from src.main import app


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


@pytest.fixture
def cli_development_dataset(tmp_path, monkeypatch):
    dataset = tmp_path / "development.json"
    dataset.write_text(json.dumps({
        "version": 1,
        "cases": [{
            "id": "dev-forecast",
            "split": "development",
            "category": "negative",
            "family": "forecast",
            "ticket": {"question": "Lợi nhuận quý tiếp theo là bao nhiêu?"},
            "expected_status": "unsupported",
        }],
        "expectations": {},
    }), encoding="utf-8")
    monkeypatch.setenv("PLANNER_RAG_ENABLED", "0")
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "0")
    return dataset


@pytest.mark.parametrize("arguments", [[], ["--mode", "mock", "--split", "development"]])
def test_cli_mock_never_calls_live_provider(cli_development_dataset, monkeypatch, capsys, arguments):
    def unexpected_provider(*args, **kwargs):
        pytest.fail("Mock CLI invoked a live provider")

    monkeypatch.setattr(planner, "get_llm", unexpected_provider)
    monkeypatch.setattr(sys, "argv", ["run_ticket_semantics", "--dataset", str(cli_development_dataset), *arguments])
    assert run_ticket_semantics.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "mock"
    assert report["cases"][0]["builder"]["status"] == "unsupported"


def test_cli_live_requires_explicit_split_before_loading_dataset(monkeypatch, capsys):
    def unexpected_load(*args, **kwargs):
        pytest.fail("CLI loaded a dataset before validating the live split")

    monkeypatch.setattr(sys, "argv", ["run_ticket_semantics", "--mode", "live"])
    monkeypatch.setattr(run_ticket_semantics, "load_cases", unexpected_load)
    with pytest.raises(SystemExit) as exc:
        run_ticket_semantics.main()
    assert exc.value.code == 2
    assert "--mode live requires an explicit --split" in capsys.readouterr().err


def test_cli_explicit_live_split_uses_runtime_provider(cli_development_dataset, monkeypatch, capsys):
    settings = SimpleNamespace(planner_llm="openai", openai_api_key="fixture-only", model_classify="fixture")
    requests = []

    def answer(messages, **kwargs):
        requests.append(json.loads(messages[1].content))
        return AIMessage(content='{"status":"unsupported"}')

    monkeypatch.setattr(run_ticket_semantics, "get_settings", lambda: settings)
    monkeypatch.setitem(app.dependency_overrides, routes.get_planner_llm, lambda: None)
    monkeypatch.setattr(planner, "get_llm", lambda *args, **kwargs: RunnableLambda(answer))
    monkeypatch.setattr(planner.llm_budget, "consume", lambda: None)
    monkeypatch.setattr(sys, "argv", [
        "run_ticket_semantics", "--dataset", str(cli_development_dataset), "--mode", "live", "--split", "development",
    ])
    assert run_ticket_semantics.main() == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "live"
    assert [case["id"] for case in report["cases"]] == ["dev-forecast"]
    assert requests == [{"question": "Lợi nhuận quý tiếp theo là bao nhiêu?", "grain": "month"}]
