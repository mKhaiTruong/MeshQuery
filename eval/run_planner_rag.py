"""Run and compare live Planner experiments on a single AR02 split."""

import argparse
import asyncio
import hashlib
import json
import os
from collections import Counter
from pathlib import Path
from subprocess import check_output

from eval.run_ticket_semantics import DATASET, PARAMETERS, SPLITS, latency, load_cases, rate, run_case, summarize
from src.agents.agentic_rag.knowledge_base import KNOWLEDGE_DIR, load_knowledge_base
from src.agents.agentic_rag.planner_context import LexicalKnowledgeRetriever, RetrievalScope
from src.agents.query_registry import DOMAIN_REGISTRY
from src.config import get_settings
from src.services.executor import DEV_MAX_ROWS_SCANNED, DevQueryValidator

ROOT = DATASET.parents[2]
EXPERIMENTS = {
    "EXP01": ("off", "off"),
    "EXP02": ("on", "off"),
    "EXP03": ("off", "on"),
    "EXP04": ("on", "on"),
}
PERIOD_FIELDS = ("grain", "period_start", "period_end", "compare_start", "compare_end")
FILTER_FIELDS = ("channels", "exclude_channels", "low_ratio")
OUTCOMES = {
    (True, True): "correct_to_correct",
    (False, True): "incorrect_to_correct",
    (True, False): "correct_to_incorrect",
    (False, False): "incorrect_to_incorrect",
}


class AuditedRetriever(LexicalKnowledgeRetriever):
    """Record the real backend's results before the Planner's secondary authorization check."""

    async def retrieve(self, question, scope):
        documents = await super().retrieve(question, scope)
        self.returned_ids = [doc.document_id for doc in documents]
        return documents


class AuditedValidator(DevQueryValidator):
    def __init__(self):
        self.checks = []
        self.estimates = []

    def validate_sql(self, domain, sql):
        check = {"domain": domain, "status": "failed"}
        self.checks.append(check)
        try:
            super().validate_sql(domain, sql)
        except Exception as exc:
            check["error"] = type(exc).__name__
            raise
        check["status"] = "passed"

    def estimate_rows(self, domain, sql, params):
        rows = super().estimate_rows(domain, sql, params)
        self.estimates.append({"domain": domain, "estimated_rows": rows})
        return rows


def benchmark_metrics(rows):
    scored = rows
    positives = [row for row in scored if row["expected_status"] == "ready"]
    checks = [row for row in rows if row["query_validator"]["checks"]]
    metrics = {}
    for stage in ("classifier", "planner"):
        stage_metrics = {}
        for name, field in (("intent", "intent"), ("metric", "metrics"), ("domain", "domains")):
            labeled = [row for row in scored if row["expected_analysis"][field]]
            stage_metrics[f"{name}_accuracy"] = rate(sum(
                not row["errors"] and (row[stage] or {}).get(field) == row["expected_analysis"][field] for row in labeled
            ), len(labeled))
        for name, fields in (("period", PERIOD_FIELDS), ("filter", FILTER_FIELDS)):
            labeled = [row for row in scored if row["expected_analysis"]["filters"] is not None]
            stage_metrics[f"{name}_accuracy"] = rate(sum(
                not row["errors"] and (actual := (row[stage] or {}).get("filters")) is not None
                and all(actual.get(key) == row["expected_analysis"]["filters"].get(key) for key in fields)
                for row in labeled
            ), len(labeled))
        stage_metrics["clarification_accuracy"] = rate(sum(
            not row["errors"] and ((row[stage] or {}).get("status") == "needs_clarification")
            == (row["expected_analysis"]["status"] == "needs_clarification") for row in scored
        ), len(scored))
        metrics[stage] = stage_metrics
    metrics["builder"] = {
        "plan_exact_match": rate(sum(
            not row["errors"] and (row["builder"] or {}).get("plan") == row["expected_plan"] for row in positives
        ), len(positives)),
        "queryplan_validation_pass_rate": rate(sum(
            row["query_validator"]["status"] == "passed" for row in checks
        ), len(checks)),
    }
    metrics["overall"] = {
        "pass": rate(sum(not row["errors"] and all(_checks(row).values()) for row in rows), len(rows)),
    }
    return metrics


def _checks(row: dict) -> dict[str, bool]:
    actual, expected = row["planner"] or {}, row["expected_analysis"]
    actual_filters, expected_filters = actual.get("filters") or {}, expected.get("filters") or {}
    checks = {"status": actual.get("status") == expected["status"]}
    if "expected_status" in row:
        checks["builder_status"] = (row["builder"] or {}).get("status") == row["expected_status"]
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


def _failure_stages(row, checks):
    stages = []
    if row["errors"]:
        return ["technical"]
    planner_fields = {"status", "intent", "metrics", "domains", *PARAMETERS}
    if failed_fields := [key for key in planner_fields if key in checks and not checks[key]]:
        classifier = row.get("classifier") or {}
        expected = row["expected_analysis"]
        stages.append("classifier" if any(
            ((classifier.get("filters") or {}).get(key) if key in PARAMETERS else classifier.get(key))
            != ((expected.get("filters") or {}).get(key) if key in PARAMETERS else expected.get(key))
            for key in failed_fields
        ) else "semantic_validation")
    if row.get("query_validator", {}).get("status") == "failed":
        stages.append("query_validator")
    elif not stages and not all(checks.values()):
        stages.append("plan_builder")
    return stages


def _metric_deltas(off, on):
    deltas = {}
    for stage, metrics in off.items():
        for name, before in metrics.items():
            after = on[stage][name]
            left, right = before["rate"], after["rate"]
            delta = right - left if left is not None and right is not None else None
            deltas[f"{stage}.{name}"] = {
                "off": before, "on": after,
                "absolute_percentage_points": delta * 100 if delta is not None else None,
                "relative_percent": delta / left * 100 if delta is not None and left else None,
            }
    return deltas


def _token_totals(rows):
    reported = [row["token_usage"] for row in rows if row.get("token_usage")]
    return {
        "cases_with_usage": len(reported),
        **{
            key: sum(usage.get(key, 0) for case in reported for usage in case.values()) if reported else None
            for key in ("input_tokens", "output_tokens", "total_tokens")
        },
    }


async def run_benchmark(experiment: str, split: str) -> dict:
    rag, examples = EXPERIMENTS[experiment]
    flags = {
        "PLANNER_RAG_ENABLED": "1" if rag == "on" else "0",
        "PLANNER_RAG_EXAMPLES": "1" if examples == "on" else "0",
    }
    previous = {key: os.environ.get(key) for key in flags}
    os.environ.update(flags)
    try:
        return await _run_benchmark(experiment, split, flags)
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


async def _run_benchmark(experiment: str, split: str, flags: dict[str, str]) -> dict:
    rag, examples = EXPERIMENTS[experiment]
    prompt_sha256 = hashlib.sha256((ROOT / "prompts/planner.md").read_bytes()).hexdigest()
    settings = get_settings()
    # Explicit synthetic evaluation principal, with Manager visibility and both fixture domains.
    scope = RetrievalScope("manager", DOMAIN_REGISTRY)
    cases = [case for case in load_cases(DATASET) if case["split"] == split]
    if split == "held_out" and len(cases) != 26:
        raise ValueError("Expected 26 AR02 held-out cases")
    authorized = {
        doc.document_id for doc in load_knowledge_base().documents
        if doc.approval_status == "approved" and doc.access_scope == "manager_analyst"
        and scope.domains.issuperset(doc.domains) and doc.category != "question_example"
    }
    rows = []
    for case in cases:
        retriever = AuditedRetriever()
        retriever.returned_ids = []
        validator = AuditedValidator()
        row = await run_case(case, "live", knowledge_scope=scope, knowledge_retriever=retriever, validator=validator)
        retrieval = row["retrieval"]
        retrieval["backend_returned_ids"] = retriever.returned_ids
        retrieval["unauthorized_document_ids"] = sorted(
            (set(retriever.returned_ids) | set(retrieval["selected_document_ids"])) - authorized
        )
        row["query_validator"] = {
            "status": (
                "failed" if any(check["status"] == "failed" for check in validator.checks)
                else "passed" if validator.checks else "not_run"
            ),
            "checks": validator.checks,
            "estimates": validator.estimates,
        }
        rows.append(row)
        print(f"{experiment} {case['id']} {len(rows)}/{len(cases)}", flush=True)
    sizes = sorted(row["retrieval"]["context_bytes"] for row in rows)
    return {
        "configuration": experiment,
        "flags": flags,
        "rag": rag,
        "examples": examples,
        "split": split,
        "experiment": {
            "revision": check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
            "prompt_sha256": prompt_sha256,
            "dataset_sha256": hashlib.sha256(DATASET.read_bytes()).hexdigest(),
            "knowledge_sha256": {
                path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(KNOWLEDGE_DIR.glob("*.yaml"))
            },
            "model": settings.model_classify,
            "provider": "OpenAI",
            "example_options": {
                key: os.getenv(key)
                for key in ("PLANNER_RAG_MAX_PER_GROUP", "PLANNER_RAG_NON_READY_TOP1")
            },
            "response_format": "json_object",
            "max_classifier_attempts": 2,
            "provider_retries": 0,
            "daily_llm_cap": settings.llm_daily_cap,
            "validator": "dev_select_only_synthetic_cost",
            "max_rows_scanned": DEV_MAX_ROWS_SCANNED,
            "max_output_tokens": settings.llm_max_tokens,
            "temperature": 0,
            "role": scope.role,
            "domains": sorted(scope.domains),
        },
        "summary": summarize(rows),
        "metrics": benchmark_metrics(rows),
        "classifier_token_usage": _token_totals(rows),
        "unauthorized_retrieval_count": sum(len(row["retrieval"]["unauthorized_document_ids"]) for row in rows),
        "retrieval_recall_at_k": None,
        "retrieval_status": dict(Counter(row["retrieval"]["status"] for row in rows)),
        "retrieval_ms": latency([row["retrieval"]["retrieval_ms"] for row in rows if rag == "on"]),
        "context_bytes": {"min": sizes[0], "max": sizes[-1], "mean": sum(sizes) / len(sizes)},
        "cases": rows,
    }


def compare_runs(off: dict, on: dict) -> dict:
    baseline, candidate = off.get("configuration"), on.get("configuration")
    compatible = (
        (off["rag"], on["rag"]) == ("off", "on")
        if baseline is None and candidate is None
        else baseline in EXPERIMENTS and candidate in EXPERIMENTS and baseline != candidate
    )
    if (
        not compatible
        or off["split"] not in SPLITS or off["split"] != on["split"]
        or off["experiment"] != on["experiment"]
    ):
        raise ValueError("Expected distinct configurations with matching split experiments")
    before, after = ({row["id"]: row for row in run["cases"]} for run in (off, on))
    if (
        not before or before.keys() != after.keys()
        or len(before) != len(off["cases"]) or len(after) != len(on["cases"])
    ):
        raise ValueError("Expected identical case IDs in both runs")
    if off["split"] == "held_out" and list(before) != list(after):
        raise ValueError("Expected identical held-out case order")
    results = []
    for case_id, old in before.items():
        new = after[case_id]
        left, right = _checks(old), _checks(new)
        if any(old.get(key) != new.get(key) for key in ("expected_analysis", "expected_plan", "expected_status")):
            raise ValueError(f"Case expectations differ: {case_id}")
        improved = [key for key in left if not left[key] and right[key]]
        regressed = [key for key in left if left[key] and not right[key]]
        technical = bool(old["errors"] or new["errors"])
        if technical:
            change = "technical_error"
        elif improved and regressed:
            change = "mixed"
        elif improved:
            change = "improved"
        elif regressed:
            change = "regressed"
        else:
            change = "unchanged"
        results.append({
            "id": case_id, "change": change,
            "outcome": "technical_error" if technical else OUTCOMES[all(left.values()), all(right.values())],
            "improved_fields": improved, "regressed_fields": regressed,
            "off_failed_checks": [key for key, passed in left.items() if not passed],
            "on_failed_checks": [key for key, passed in right.items() if not passed],
            "off_failure_stages": _failure_stages(old, left),
            "on_failure_stages": _failure_stages(new, right),
            "off_errors": old["errors"], "on_errors": new["errors"],
        })
    return {
        "split": off["split"],
        "baseline": off.get("configuration", "off"),
        "candidate": on.get("configuration", "on"),
        "experiment": off["experiment"],
        "counts": dict(Counter(row["change"] for row in results)),
        "outcome_counts": dict(Counter(row["outcome"] for row in results)),
        "metrics": _metric_deltas(off.get("metrics", {}), on.get("metrics", {})),
        "unauthorized_retrieval": {
            "off": off.get("unauthorized_retrieval_count"), "on": on.get("unauthorized_retrieval_count"),
        },
        "token_usage": {"off": _token_totals(off["cases"]), "on": _token_totals(on["cases"])},
        "technical_errors": {
            run.get("configuration", run["rag"]): dict(Counter(error for row in run["cases"] for error in row["errors"]))
            for run in (off, on)
        },
        "off": {"latency": off["summary"]["latency"], "context_bytes": off["context_bytes"]},
        "on": {"latency": on["summary"]["latency"], "retrieval_ms": on["retrieval_ms"], "context_bytes": on["context_bytes"]},
        "cases": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Live OpenAI calls on one dataset split")
    run.add_argument("--split", choices=SPLITS, help="Defaults to held_out with --experiment")
    configuration = run.add_mutually_exclusive_group(required=True)
    configuration.add_argument("--experiment", choices=EXPERIMENTS)
    configuration.add_argument("--rag", choices=("off", "on"), help="Alias for EXP01 or EXP02")
    run.add_argument("--output", type=Path, required=True)
    compare = commands.add_parser("compare")
    compare.add_argument("--baseline", "--off", dest="baseline", type=Path, required=True)
    compare.add_argument("--candidate", "--on", dest="candidate", type=Path, required=True)
    compare.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error(f"Output already exists: {args.output}")
    if args.command == "run":
        if not get_settings().openai_api_key:
            parser.error("Live mode requires OPENAI_API_KEY")
        experiment = args.experiment or ("EXP02" if args.rag == "on" else "EXP01")
        split = args.split or ("development" if args.rag else "held_out")
        result = asyncio.run(run_benchmark(experiment, split))
        failed = any(row["errors"] for row in result["cases"]) or bool(result["unauthorized_retrieval_count"])
    else:
        result = compare_runs(json.loads(args.baseline.read_text(encoding="utf-8")), json.loads(args.candidate.read_text(encoding="utf-8")))
        failed = bool(result["counts"].get("technical_error")) or any(result["unauthorized_retrieval"].values())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as output:
        output.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(f"Results: {args.output}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
