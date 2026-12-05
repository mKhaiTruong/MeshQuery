"""AR11 handoff: validate frozen labels offline, or explicitly run paid live evaluation.

Reuse the existing dataset loader, plan snapshot, run_case and scoring functions.
Unlike the AR02 RAG CLI, this runner accepts a separate dataset and supplies the
Manager knowledge scope for both Business RAG and the semantic metric verifier.
"""

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from eval.run_ticket_semantics import load_cases, plan_snapshot, run_case, summarize
from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.plan_builder import build_query_plan
from src.agents.planner import PlannerAnalysis
from src.agents.query_registry import DOMAIN_REGISTRY
from src.config import get_settings
from src.services.executor import DEV_MAX_ROWS_SCANNED, DevQueryValidator

ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "eval/datasets/planner_unseen_v1.yaml"


def validate_labels(cases: list[dict]) -> dict:
    """Check schema and contract snapshots only; never classify questions or call a provider."""
    if not cases or any(case["split"] != "held_out" for case in cases):
        raise ValueError("AR11 requires a nonempty, held_out-only dataset")
    for case in cases:
        analysis = PlannerAnalysis.model_validate_json(json.dumps(case["expected_analysis"]))
        built = build_query_plan(analysis, validator=DevQueryValidator(), max_rows_scanned=DEV_MAX_ROWS_SCANNED)
        if built.status != case["expected_status"]:
            raise ValueError(f"Label status incompatible with contract: {case['id']}")
        actual = plan_snapshot(built.plan, built.bindings) if built.plan else None
        if actual != case["expected_plan"]:
            raise ValueError(f"Expected plan incompatible with contract: {case['id']}")
    return {
        "mode": "label_validation_only_not_model_accuracy", "provider_calls": 0,
        "cases": len(cases),
        "by_status": dict(Counter(case["expected_status"] for case in cases)),
        "ready_by_intent": dict(Counter(
            case["expected_analysis"]["intent"] for case in cases if case["expected_status"] == "ready"
        )),
    }


async def run_live(cases: list[dict]) -> dict:
    """Evaluate unseen tickets through the existing live Planner/Builder; no SQL is executed."""
    scope = RetrievalScope("manager", DOMAIN_REGISTRY)
    rows = [await run_case(case, "live", knowledge_scope=scope) for case in cases]
    return {
        "mode": "live", "model": get_settings().model_classify,
        "scope": {"role": scope.role, "knowledge_domains": sorted(scope.domains)},
        "rag": {flag: os.getenv(flag, "0") == "1" for flag in ("PLANNER_RAG_ENABLED", "PLANNER_RAG_EXAMPLES")},
        "validator": "dev_select_only_synthetic_cost", "summary": summarize(rows), "cases": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--live", action="store_true", help="Call paid providers; without this, labels are checked offline")
    parser.add_argument("--output", type=Path, help="JSON result file; required for --live, preferably outside the repo")
    args = parser.parse_args(argv)
    if args.live and args.output is None:
        parser.error("--live requires --output to retain evaluation evidence")
    if args.output and args.output.resolve() == args.dataset.resolve():
        parser.error("Output must not overwrite the frozen dataset")
    cases = load_cases(args.dataset)
    report = validate_labels(cases)
    if args.live:
        if not get_settings().openai_api_key:
            parser.error("--live requires OPENAI_API_KEY; offline validation does not")
        report = asyncio.run(run_live(cases))
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=False)
    report.update(
        dataset_sha256=hashlib.sha256(args.dataset.read_bytes()).hexdigest(),
        code_revision=revision.stdout.strip() if revision.returncode == 0 else None,
        generated_at=datetime.now(UTC).isoformat(),
    )
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload, encoding="utf-8")
    print(json.dumps(report.get("summary", report), ensure_ascii=False, indent=2))
    if args.live:
        return int(any(row["errors"] for row in report["cases"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
