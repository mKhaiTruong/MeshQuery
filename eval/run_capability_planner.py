"""INT02.1 B-only benchmark. Mock output verifies Planner contracts, not model accuracy."""

import argparse
import asyncio
import json
from pathlib import Path

import yaml
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from eval.planner_runtime import run_runtime_case, runtime_snapshot
from eval.run_ticket_semantics import plan_snapshot

DATASET = Path(__file__).parent / "datasets" / "capability_planner_int021.yaml"


def matches(actual, expected) -> bool:
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(key in actual and matches(actual[key], value) for key, value in expected.items())
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(
            matches(a, e) for a, e in zip(actual, expected, strict=True)
        )
    return actual == expected


async def run_suite(dataset: Path = DATASET, mode: str = "mock") -> dict:
    if mode not in {"mock", "live"}:
        raise ValueError("Mode must be mock or live")
    cases = yaml.safe_load(dataset.read_text(encoding="utf-8"))["cases"]
    configuration = runtime_snapshot(mode=mode)
    rows = []
    for case in cases:
        mock_classifier = case["mock_classifier"]
        responses = [mock_classifier]
        if mock_classifier.get("intent") == "query_metric":
            responses.append({
                "verdict": "match", "metric": mock_classifier["metrics"][0], "quote": case["question"],
            })
        mock_responses = iter(responses)
        llm = RunnableLambda(lambda _: AIMessage(content=json.dumps(next(mock_responses)))) if mode == "mock" else None
        trace = await run_runtime_case({"question": case["question"]}, llm=llm)
        outputs = []
        for response in (r for call in trace["calls"] if call["stage"] == "classifier" for r in call["responses"]):
            try:
                outputs.append(json.loads(response["raw"]))
            except (ValueError, TypeError):
                outputs.append(None)
        run, built = trace["planner_run"], trace["builder_result"]
        if run is None or built is None:
            rows.append({
                "id": case["id"], "classifier_ok": False, "planner_ok": False, "handoff_ok": False,
                "classifier": outputs, "planner": None, "handoff": None, "http_status": trace["http_status"],
            })
            continue
        analysis = run.analysis.model_dump(mode="json")
        output = {
            "availability": built.proposal.availability if built.proposal else "runtime_supported" if built.plan else None,
            "approvable_plan": built.plan is not None,
            "binding_count": len(built.bindings),
            "proposal": built.proposal.model_dump(mode="json") if built.proposal else None,
        }
        if built.plan is not None:
            output["query_plan"] = plan_snapshot(built.plan, built.bindings)
        rows.append({
            "id": case["id"],
            "classifier_ok": matches(outputs[-1] if outputs else None, case["expected_classifier"]),
            "planner_ok": matches(analysis, case["expected_analysis"]),
            "handoff_ok": matches(output, case["expected_handoff"]),
            "classifier": outputs,
            "planner": analysis,
            "handoff": output,
        })
    return {
        "configuration_snapshot": configuration,
        "mode": mode,
        "scope": "planner_and_plan_handoff_only",
        "summary": {key: sum(row[key] for row in rows) for key in ("classifier_ok", "planner_ok", "handoff_ok")},
        "count": len(rows),
        "cases": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("mock", "live"), default="mock", help="Live calls the paid provider.")
    parser.add_argument("--dataset", type=Path, default=DATASET)
    args = parser.parse_args()
    report = asyncio.run(run_suite(args.dataset, args.mode))
    print(json.dumps(report, indent=2))
    return int(any(count != report["count"] for count in report["summary"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
