"""Run and compare the AR03.1 Planner experiment on AR02 development cases."""

import argparse
import asyncio
import hashlib
import json
import os
from collections import Counter
from pathlib import Path

from eval.run_ticket_semantics import DATASET, PARAMETERS, latency, load_cases, run_case, summarize
from src.agents.agentic_rag.knowledge_base import KNOWLEDGE_DIR
from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.query_registry import DOMAIN_REGISTRY
from src.config import get_settings


def _checks(row: dict) -> dict[str, bool]:
    actual, expected = row["planner"] or {}, row["expected_analysis"]
    actual_filters, expected_filters = actual.get("filters") or {}, expected.get("filters") or {}
    checks = {"status": actual.get("status") == expected["status"]}
    for key in ("intent", "metrics", "domains"):
        if expected.get(key):
            checks[key] = actual.get(key) == expected[key]
    if expected_filters:
        checks.update({key: actual_filters.get(key) == expected_filters.get(key) for key in PARAMETERS})
    for key in ("metric_scope", "ranking", "threshold", "trend_periods"):
        if expected.get(key) is not None:
            checks[key] = actual.get(key) == expected[key]
    if row["expected_plan"] is not None:
        checks["plan"] = (row["builder"] or {}).get("plan") == row["expected_plan"]
    else:
        checks["no_plan"] = (row["builder"] or {}).get("plan") is None
    return checks


async def run_development(rag: str) -> dict:
    os.environ["PLANNER_RAG_ENABLED"] = "1" if rag == "on" else "0"
    settings = get_settings()
    # Explicit synthetic evaluation principal, with Manager visibility and both fixture domains.
    scope = RetrievalScope("manager", DOMAIN_REGISTRY)
    cases = [case for case in load_cases(DATASET) if case["split"] == "development"]
    rows = [await run_case(case, "live", knowledge_scope=scope) for case in cases]
    sizes = sorted(row["retrieval"]["context_bytes"] for row in rows)
    return {
        "rag": rag,
        "split": "development",
        "experiment": {
            "dataset_sha256": hashlib.sha256(DATASET.read_bytes()).hexdigest(),
            "knowledge_sha256": {
                path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(KNOWLEDGE_DIR.glob("*.yaml"))
            },
            "model": settings.model_classify,
            "max_output_tokens": settings.llm_max_tokens,
            "temperature": 0,
            "role": scope.role,
            "domains": sorted(scope.domains),
        },
        "summary": summarize(rows),
        "retrieval_status": dict(Counter(row["retrieval"]["status"] for row in rows)),
        "retrieval_ms": latency([row["retrieval"]["retrieval_ms"] for row in rows if rag == "on"]),
        "context_bytes": {"min": sizes[0], "max": sizes[-1], "mean": sum(sizes) / len(sizes)},
        "cases": rows,
    }


def compare_runs(off: dict, on: dict) -> dict:
    if (
        off["rag"] != "off" or on["rag"] != "on"
        or off["split"] != "development" or on["split"] != "development"
        or off["experiment"] != on["experiment"]
    ):
        raise ValueError("Expected matching development experiments in OFF, ON order")
    before, after = ({row["id"]: row for row in run["cases"]} for run in (off, on))
    if not before or before.keys() != after.keys():
        raise ValueError("Expected identical case IDs in both runs")
    results = []
    for case_id, old in before.items():
        new = after[case_id]
        left, right = _checks(old), _checks(new)
        if old["expected_analysis"] != new["expected_analysis"] or old["expected_plan"] != new["expected_plan"]:
            raise ValueError(f"Case expectations differ: {case_id}")
        improved = [key for key in left if not left[key] and right[key]]
        regressed = [key for key in left if left[key] and not right[key]]
        if old["errors"] or new["errors"]:
            change = "technical_error"
        elif improved and regressed:
            change = "mixed"
        elif improved:
            change = "improved"
        elif regressed:
            change = "regressed"
        else:
            change = "unchanged"
        results.append({"id": case_id, "change": change, "improved_fields": improved, "regressed_fields": regressed})
    return {
        "counts": dict(Counter(row["change"] for row in results)),
        "off": {"latency": off["summary"]["latency"], "context_bytes": off["context_bytes"]},
        "on": {"latency": on["summary"]["latency"], "retrieval_ms": on["retrieval_ms"], "context_bytes": on["context_bytes"]},
        "cases": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Live OpenAI calls on development only")
    run.add_argument("--rag", choices=("off", "on"), required=True)
    run.add_argument("--output", type=Path, required=True)
    compare = commands.add_parser("compare")
    compare.add_argument("--off", type=Path, required=True)
    compare.add_argument("--on", type=Path, required=True)
    compare.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "run":
        if not get_settings().openai_api_key:
            parser.error("Live mode requires OPENAI_API_KEY")
        result = asyncio.run(run_development(args.rag))
        failed = any(row["errors"] for row in result["cases"])
    else:
        result = compare_runs(json.loads(args.off.read_text(encoding="utf-8")), json.loads(args.on.read_text(encoding="utf-8")))
        failed = bool(result["counts"].get("technical_error"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Results: {args.output}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
