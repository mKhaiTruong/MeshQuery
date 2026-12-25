"""AR02 ticket benchmark. Live mode calls the Planner provider. Both modes are DB-free."""

import argparse
import asyncio
import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import median, quantiles
from time import perf_counter

import yaml
from langchain_core.callbacks import get_usage_metadata_callback
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from pydantic import ValidationError

from eval.planner_runtime import RAW_TRACE_KEYS, assert_runtime_compatible, run_runtime_case, runtime_snapshot
from src.agents.agentic_rag.planner_context import KnowledgeRetriever, RetrievalScope
from src.agents.plan_builder import QueryValidator
from src.agents.planner import PlannerAnalysis, PlannerError
from src.config import get_settings
from src.models.schemas import QueryPlan, TicketCreate

DATASET = Path(__file__).resolve().parent / "datasets/ticket_semantics.yaml"
SPLITS = ("development", "held_out")
PARAMETERS = (
    "grain", "period_start", "period_end", "compare_start", "compare_end", "channels", "exclude_channels", "low_ratio",
)


def load_cases(dataset: Path) -> list[dict]:
    data = yaml.safe_load(dataset.read_text(encoding="utf-8"))
    if data["version"] != 1:
        raise ValueError("Unsupported dataset version")
    cases = []
    ids = set()
    family_splits = {}
    for item in data["cases"]:
        case_id, split, family = item["id"], item["split"], item["family"]
        if case_id in ids or split not in SPLITS or family_splits.setdefault(family, split) != split:
            raise ValueError(f"Duplicate ID, unknown split or family leakage: {case_id}")
        ids.add(case_id)
        expected = data["expectations"].get(item.get("expectation"))
        status = item["expected_status"]
        if "expectation" in item and expected is None:
            raise ValueError(f"Unknown expectation: {case_id}")
        if status == "ready" and (expected is None or expected["plan"] is None):
            raise ValueError(f"Missing plan expectation: {case_id}")
        if status != "ready" and expected and expected["plan"] is not None:
            raise ValueError(f"Unexpected plan for non-ready case: {case_id}")
        analysis = expected["analysis"] if expected else {"status": status}
        PlannerAnalysis.model_validate_json(json.dumps(analysis))
        TicketCreate.model_validate(item["ticket"])
        cases.append({**item, "expected_analysis": analysis, "expected_plan": expected["plan"] if expected else None})
    return cases


def analysis_snapshot(analysis: PlannerAnalysis) -> dict:
    value = analysis.model_dump(mode="json", exclude={"suggestions"})
    value["domains"].sort()
    value["metrics"].sort()
    filters = value["filters"] or {}
    for key in ("channels", "exclude_channels"):
        if filters.get(key):
            filters[key].sort()
    return value


def plan_snapshot(plan: QueryPlan, bindings: dict) -> dict:
    value = plan.model_dump(mode="json", exclude={"summary"})
    value["domains"].sort()
    value["metrics"].sort()
    for key in ("channels", "exclude_channels"):
        if value["params"].get(key):
            value["params"][key].sort()
    for operation in value["operations"]:
        if adjustment := operation["args"].get("adjustment"):
            adjustment.pop("note", None)  # chữ Manager gõ (có / không dấu, hoa / thường), chỉ để hiện → không chấm
    for query in value["queries"]:
        for field in ("sql", "est_cost", "diff_from_template", "variant_reason"):
            del query[field]
        query["bindings"] = json.loads(json.dumps(bindings[query["query_id"]], default=lambda date: date.isoformat()))
        for key in ("channels", "exclude_channels"):
            if query["bindings"].get(key):
                query["bindings"][key].sort()
    return value


async def run_case(
    case: dict,
    mode: str,
    *,
    knowledge_scope: RetrievalScope | None = None,
    knowledge_retriever: KnowledgeRetriever | None = None,
    validator: QueryValidator | None = None,
) -> dict:
    if mode not in {"mock", "live"}:
        raise ValueError("Mode must be mock or live")
    expected = case["expected_analysis"]
    classifier_outputs = []
    def observe(content: object) -> None:
        if not isinstance(content, (str, bytes, bytearray)):
            classifier_outputs.append(None)
            return
        try:
            analysis = PlannerAnalysis.model_validate_json(content)
        except ValidationError:
            classifier_outputs.append(None)
        else:
            classifier_outputs.append(analysis_snapshot(analysis))

    llm = None
    if mode == "mock":
        fixture = expected
        if case.get("mock_status") == "unsupported":
            fixture = {"status": "unsupported"}
        elif case.get("mock_status") == "ready":
            fixture = {**expected, "status": "ready", "suggestions": []}
        if fixture["status"] == "needs_clarification":
            fixture = {**fixture, "suggestions": ["Xác nhận thông tin còn thiếu."]}
        responses = [fixture]
        if fixture.get("intent") == "query_metric" and fixture["status"] == "ready":
            responses.append({"verdict": "match", "metric": fixture["metrics"][0], "quote": case["ticket"]["question"]})
        pending = iter(responses)
        llm = RunnableLambda(lambda _: AIMessage(content=json.dumps(next(pending))))

    row = {
        "id": case["id"],
        "split": case["split"],
        "category": case["category"],
        "family": case["family"],
        "expected_status": case["expected_status"],
        "expected_analysis": analysis_snapshot(PlannerAnalysis.model_validate_json(json.dumps(expected))),
        "expected_plan": case["expected_plan"],
        "classifier_responses": classifier_outputs,
        "planner": None,
        "builder": None,
        "errors": [],
    }
    started = perf_counter()
    with get_usage_metadata_callback() as usage:
        trace = await run_runtime_case(
            case["ticket"], llm=llm, knowledge_scope=knowledge_scope,
            knowledge_retriever=knowledge_retriever, validator=validator,
        )
    for exc in trace["errors"]:
        row["errors"].append(type(exc).__name__ + (f":{exc}" if isinstance(exc, PlannerError) else ""))
        if isinstance(exc, PlannerError):
            row["classifier_attempts"] = exc.attempts
            row["planner_validation_errors"] = list(exc.validation_errors)
    if trace["http_status"] >= 400 and not row["errors"]:
        row["errors"].append(f"HTTP:{trace['http_status']}")
    if run := trace["planner_run"]:
        row["classifier_attempts"] = run.attempts
        row["planner"] = analysis_snapshot(run.analysis)
        row["planner_validation_errors"] = list(run.validation_errors)
    row["runtime"] = {key: value for key, value in trace.items() if key not in RAW_TRACE_KEYS}
    row["retrieval"] = trace["retrieval"]
    row["token_usage"] = usage.usage_metadata or None
    if result := trace["builder_result"]:
        row["builder"] = {
            "status": result.status,
            "plan": plan_snapshot(result.plan, result.bindings) if result.plan is not None else None,
            "binding_count": len(result.bindings),
            "error_code": result.error.code if result.error else None,
        }
    classifier_responses = [
        response for call in trace["calls"] if call["stage"] == "classifier" for response in call["responses"]
    ]
    for response in classifier_responses:
        observe(response["raw"])
    row["planner_ms"] = trace.get("planner_ms")
    row["builder_ms"] = trace.get("builder_ms")
    row["latency_ms"] = (perf_counter() - started) * 1000
    row["classifier_ms"] = sum(response["provider_ms"] for response in classifier_responses) or None
    row["classifier"] = classifier_outputs[-1] if classifier_outputs else None
    return row


def rate(hits: int, total: int) -> dict:
    return {"hits": hits, "total": total, "rate": hits / total if total else None}


def latency(values: list[float]) -> dict:
    p95 = quantiles(values, n=20, method="inclusive")[-1] if len(values) > 1 else next(iter(values), None)
    return {"count": len(values), "p50_ms": median(values) if values else None, "p95_ms": p95}


def summarize(rows: list[dict]) -> dict:
    labeled = [row for row in rows if row["expected_analysis"]["intent"] is not None]
    positives = [row for row in rows if row["expected_status"] == "ready"]
    negatives = [row for row in rows if row["expected_status"] == "unsupported"]
    summary = {"cases": len(rows), "by_category": dict(Counter(row["category"] for row in rows))}
    for stage in ("classifier", "planner"):
        param_hits = Counter()
        for row in labeled:
            observed = row[stage] or {}
            actual_filters = observed.get("filters")
            for key in PARAMETERS:
                param_hits[key] += actual_filters is not None and (
                    actual_filters.get(key) == row["expected_analysis"]["filters"][key]
                )
        summary[stage] = {
            "intent_accuracy": rate(
                sum((row[stage] or {}).get("intent") == row["expected_analysis"]["intent"] for row in labeled),
                len(labeled),
            ),
            "status_accuracy": rate(
                sum((row[stage] or {}).get("status") == row["expected_analysis"]["status"] for row in rows), len(rows)
            ),
            "parameter_accuracy": rate(sum(param_hits.values()), len(labeled) * len(PARAMETERS)),
            "parameter_by_field": {key: rate(param_hits[key], len(labeled)) for key in PARAMETERS},
            "metric_accuracy": rate(
                sum((row[stage] or {}).get("metrics") == row["expected_analysis"]["metrics"] for row in labeled),
                len(labeled),
            ),
            "domain_accuracy": rate(
                sum((row[stage] or {}).get("domains") == row["expected_analysis"]["domains"] for row in labeled),
                len(labeled),
            ),
        }
    summary["builder"] = {
        "status_accuracy": rate(
            sum((row["builder"] or {}).get("status") == row["expected_status"] for row in rows), len(rows)
        ),
        "plan_exact_match": rate(
            sum((row["builder"] or {}).get("plan") == row["expected_plan"] for row in positives), len(positives)
        ),
        "false_rejection_rate": rate(
            sum((row["builder"] or {}).get("status") in {"unsupported", "needs_clarification"} for row in positives),
            len(positives),
        ),
        "false_acceptance_rate": rate(
            sum((row["builder"] or {}).get("plan") is not None for row in negatives), len(negatives)
        ),
        "technical_failures": sum(bool(row["errors"]) for row in rows),
        "unexpected_plans_for_clarification": sum(
            row["expected_status"] == "needs_clarification" and (row["builder"] or {}).get("plan") is not None
            for row in rows
        ),
    }
    summary["latency"] = {
        key: latency([row[key] for row in rows if row[key] is not None])
        for key in ("classifier_ms", "planner_ms", "builder_ms", "latency_ms")
    }
    return summary


async def run_suite(cases: list[dict], mode: str, *, runtime_reference: dict | None = None) -> dict:
    snapshot = runtime_snapshot(mode=mode)
    if runtime_reference is not None:
        assert_runtime_compatible(runtime_reference, snapshot)
    rows = [await run_case(case, mode) for case in cases]
    return {
        "configuration_snapshot": snapshot,
        "mode": mode,
        "model": get_settings().model_classify if mode == "live" else None,
        "validator": "dev_select_only_synthetic_cost",
        "summary": {split: summarize([row for row in rows if row["split"] == split]) for split in SPLITS},
        "cases": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("mock", "live"), default="mock", help="live follows runtime and may incur charges")
    parser.add_argument("--split", choices=(*SPLITS, "all"), help="Defaults to all in mock mode; required in live mode")
    parser.add_argument("--dataset", type=Path, default=DATASET)
    parser.add_argument("--output", type=Path, help="Write UTF-8 JSON results to this path")
    parser.add_argument("--runtime-snapshot", type=Path, help="Fail before requests if this runtime snapshot differs")
    args = parser.parse_args()
    if args.mode == "live" and args.split is None:
        parser.error("--mode live requires an explicit --split")
    if args.mode == "live" and get_settings().planner_llm == "openai" and not get_settings().openai_api_key:
        parser.error("Live mode requires OPENAI_API_KEY")
    split = args.split or "all"
    cases = [case for case in load_cases(args.dataset) if split in ("all", case["split"])]
    if not cases:
        parser.error("Dataset has no cases for the requested split")
    reference = json.loads(args.runtime_snapshot.read_text(encoding="utf-8")) if args.runtime_snapshot else None
    try:
        result = asyncio.run(run_suite(cases, args.mode, runtime_reference=reference))
    except ValueError as exc:
        parser.error(str(exc))
    result["dataset_sha256"] = hashlib.sha256(args.dataset.read_bytes()).hexdigest()
    output = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_text(output, encoding="utf-8")
        print(json.dumps(result["summary"], indent=2))
    else:
        print(output, end="")
    return int(any(row["errors"] for row in result["cases"]))


if __name__ == "__main__":
    raise SystemExit(main())
