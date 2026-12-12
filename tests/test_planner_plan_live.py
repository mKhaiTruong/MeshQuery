import json
import sys

import pytest
import yaml
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from eval import run_planner_plan_live
from eval.run_capability_planner import DATASET
from src.api import routes
from src.main import app


@pytest.mark.parametrize(
    ("case_id", "analysis_status", "builder_status", "exit_code"),
    [
        ("query", "ready", "ready", 0),
        ("sales-channel", "ready", "unsupported", 1),
        ("ambiguous", "needs_clarification", "needs_clarification", 0),
    ],
)
def test_plan_diagnostic_cli_exit_code(monkeypatch, capsys, case_id, analysis_status, builder_status, exit_code):
    data = yaml.safe_load(DATASET.read_text(encoding="utf-8"))
    case = next(item for item in data["cases"] if item["id"] == case_id)
    candidate = case["mock_classifier"]
    responses = [candidate]
    if candidate["status"] == "ready":
        responses.append({
            "verdict": "match",
            "metric": candidate["metrics"][0],
            "quote": case["question"].split(" tháng", 1)[0],
        })
    pending = iter(responses)
    llm = RunnableLambda(lambda _: AIMessage(content=json.dumps(next(pending))))
    monkeypatch.setenv("PLANNER_RAG_ENABLED", "0")
    monkeypatch.setenv("PLANNER_RAG_EXAMPLES", "0")
    monkeypatch.setitem(app.dependency_overrides, routes.get_planner_llm, lambda: llm)
    monkeypatch.setattr(sys, "argv", ["run_planner_plan_live", "--question", case["question"]])

    assert run_planner_plan_live.main() == exit_code
    report = json.loads(capsys.readouterr().out)
    assert report["b02"]["analysis"]["status"] == analysis_status
    assert report["b03"]["status"] == builder_status
    assert (report["b03"]["query_plan"] is not None) == (builder_status == "ready")
