"""Run the frozen DATA-08 held-out suite against the Gate 1 ticket API."""

import argparse
import asyncio
import hashlib
import json
import logging
import math
import sys
import traceback
from collections import Counter
from datetime import UTC, datetime
from decimal import InvalidOperation
from pathlib import Path
from time import perf_counter

import httpx
import yaml
from langchain_core.callbacks import get_usage_metadata_callback
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda
from pydantic import ValidationError

from eval.cost_latency import (
    attach_cost_report,
    cost_markdown,
    load_pricing,
    measure_case,
    measure_suite,
    repository_snapshot,
)
from eval.gate1_scoring import (
    CLARIFY,
    PLAN_FIELDS,
    READY,
    UNSUPPORTED,
    canonical_plan,
    mismatches,
    observed_plan,
    score,
    summarize,
)
from eval.planner_runtime import RAW_TRACE_KEYS, override_rag_flags, run_runtime_case, runtime_snapshot
from src.agents.capability_registry import CAPABILITY_REGISTRY
from src.agents.plan_builder import build_query_plan
from src.agents.planner import PlannerAnalysis, PlannerError
from src.config import get_settings
from src.models.schemas import QueryPlan, TicketCreate, TicketView
from src.services.executor import DEV_MAX_ROWS_SCANNED, DevQueryValidator

DATASET = Path(__file__).resolve().parent / "datasets/gate1_heldout_v1.yaml"
CHECKSUM = DATASET.with_suffix(".sha256")
LOGGER = logging.getLogger(__name__)


class FewShotFailures(logging.Handler):
    """Capture retrieval failures that the production Planner handles with a fallback."""

    def __init__(self):
        super().__init__(logging.WARNING)
        self.events = []

    def emit(self, record):
        event = record.getMessage().split(maxsplit=1)[0]
        if event in {"planner_rag_retrieval_timeout", "planner_rag_retrieval_failed;"}:
            self.events.append(event.rstrip(";"))


def dataset_digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def load_dataset():
    digest = dataset_digest(DATASET)
    if digest != CHECKSUM.read_text(encoding="ascii").split()[0]:
        raise ValueError("Frozen dataset checksum mismatch")
    data = yaml.safe_load(DATASET.read_text(encoding="utf-8"))
    if data["version"] != 1:
        raise ValueError("Unsupported dataset version")
    cases = data["cases"]
    if len(cases) != 30 or len({case["id"] for case in cases}) != 30:
        raise ValueError("Expected 30 unique case IDs")
    if Counter(case["category"] for case in cases) != dict.fromkeys(CAPABILITY_REGISTRY, 5):
        raise ValueError("Expected five questions per capability")
    if Counter(case["expected_status"] for case in cases) != {READY: 24, CLARIFY: 4, UNSUPPORTED: 2}:
        raise ValueError("Unexpected status distribution")
    for case in cases:
        label = data["expectations"][case["expectation"]]
        analysis = PlannerAnalysis.model_validate_json(json.dumps(label["analysis"]))
        ready = case["expected_status"] == READY
        if (
            case["split"] != "held_out" or case["difficulty"] not in {"easy", "medium", "hard"}
            or not case["coverage_tags"] or not case["label_reason"]
            or case["expected_intent"] != analysis.intent
            or analysis.status != ("ready" if ready else case["expected_status"])
            or (ready and analysis.intent != case["category"])
            or (label["plan"] is not None) != ready
            or case["expected_fields"] != (list(PLAN_FIELDS) if ready else [])
        ):
            raise ValueError(f"Invalid label for {case['id']}")
        case["ticket"] = TicketCreate.model_validate(case["ticket"]).model_dump(mode="json")
        case["analysis"] = analysis
        case["expected"] = {
            "status": case["expected_status"], "intent": case["expected_intent"],
            "metrics": sorted(analysis.metrics), "plan": canonical_plan(label["plan"]),
        }
    return cases, digest


def validate_labels(cases):
    """Cross-check independent labels against the production builder without calling a model."""
    for case in cases:
        built = build_query_plan(case["analysis"], validator=DevQueryValidator(), max_rows_scanned=DEV_MAX_ROWS_SCANNED)
        plan = QueryPlan.model_validate(built.plan.model_dump(mode="json")) if built.plan else None
        fields = observed_plan(plan, built.bindings) if plan else None
        if built.status != case["analysis"].status or fields != case["expected"]["plan"]:
            differences = mismatches(case["expected"]["plan"], fields, "plan")
            raise ValueError(f"Plan label mismatch for {case['id']}: {differences}")


def mock_llm(case):
    fixture = case["analysis"].model_dump(mode="json")
    if fixture["status"] == CLARIFY:
        fixture["suggestions"] = ["Xác nhận thông tin để tiếp tục."]
    responses = [fixture]
    if fixture["intent"] == "query_metric":
        responses.append({"verdict": "match", "metric": fixture["metrics"][0], "quote": case["ticket"]["question"]})
    pending = iter(responses)
    return RunnableLambda(lambda _: AIMessage(content=json.dumps(next(pending))))


def observe(row, trace):
    actual = row["actual"]
    row["runtime"] = {key: value for key, value in trace.items() if key not in RAW_TRACE_KEYS}
    attempts = [call["attempts"] for call in trace["calls"] if "attempts" in call]
    row["retry_count"] = sum(max(0, count - 1) for count in attempts) if attempts else None
    if trace["http_status"] >= 400:
        error = next(iter(trace["errors"]), None)
        prediction = isinstance(error, PlannerError) and str(error) == "invalid_planner_output"
        row["error_kind"] = "prediction" if prediction else "infrastructure"
        reason = str(error) if isinstance(error, PlannerError) else trace["response"].get("code")
        row["failure_reason"] = f"POST tickets HTTP {trace['http_status']}: {reason or 'API error'}"
        return

    view = TicketView.model_validate(trace["response"])
    actual["status"] = view.ticket.status
    actual["plan_http_status"] = trace["plan_http_status"]
    if run := trace["planner_run"]:
        actual.update(intent=run.analysis.intent, metrics=sorted(run.analysis.metrics))
    for call in trace["calls"]:
        if error := call.get("error"):
            row.update(
                error_kind="prediction" if error == "invalid_planner_output" else "infrastructure",
                failure_reason=f"{call['stage']}: {error}",
            )
    if trace["plan_http_status"] == 200:
        try:
            plan = QueryPlan.model_validate(trace["plan_response"])
        except ValidationError:
            actual["plan_schema_valid"] = False
            return
        actual["plan_schema_valid"] = True
        built = trace["builder_result"] if actual["status"] == READY else trace["proposal_builder_result"]
        try:
            actual["plan"] = observed_plan(plan, built.bindings if built else {})
        except (KeyError, TypeError, ValueError, InvalidOperation):
            row["exception_traceback"] = traceback.format_exc()
            LOGGER.exception("Gate 1 plan normalization failed for %s", row["case_id"])
            row.update(error_kind="prediction", failure_reason="QueryPlan business fields or bindings are invalid")
    elif trace["plan_http_status"] != 409:
        row.update(error_kind="infrastructure", failure_reason=f"GET plan HTTP {trace['plan_http_status']}")


@measure_case
async def run_case(case, mode, timeout, iteration):
    row = {
        "case_id": case["id"], "category": case["category"], "iteration": iteration,
        "question": case["ticket"]["question"], "request": case["ticket"],
        "expected": case["expected"], "expected_fields": case["expected_fields"],
        "actual": {}, "error_kind": None, "failure_reason": None, "retry_count": None,
    }
    start = perf_counter()
    few_shot = FewShotFailures()
    logger = logging.getLogger("ai20k.planner")
    logger.addHandler(few_shot)
    stage = "runtime adapter"
    with get_usage_metadata_callback() as usage:
        try:
            async with asyncio.timeout(timeout):
                trace = await run_runtime_case(
                    case["ticket"], llm=mock_llm(case) if mode == "mock" else None, read_gate1_plan=True,
                )
                stage = "API response processing"
                observe(row, trace)
        except Exception as exc:
            reason = "Gate 1 request timed out" if isinstance(exc, (TimeoutError, httpx.TimeoutException)) else (
                f"Gate 1 {stage} failed ({type(exc).__name__})"
            )
            row.update(error_kind="infrastructure", failure_reason=reason, exception_traceback=traceback.format_exc())
            LOGGER.exception("Gate 1 case %s iteration %s failed during %s", case["id"], iteration, stage)
        finally:
            logger.removeHandler(few_shot)
    row["few_shot_failures"] = few_shot.events
    row["latency_ms"] = (perf_counter() - start) * 1_000
    row["token_usage"] = usage.usage_metadata or None
    return score(row)


@measure_suite
async def run_suite(cases, mode, repeat, timeout, prices=None):
    # Few-shot retrieval can embed questions, even with a mocked classifier.
    overrides = {"PLANNER_RAG_EXAMPLES": "0"} if mode == "mock" else {}
    with override_rag_flags(overrides) as flags:
        configuration = runtime_snapshot(mode=mode, flag_overrides=flags["applied"])
        rows = [
            await run_case(case, mode, timeout, iteration)
            for iteration in range(1, repeat + 1) for case in cases
        ]
    return {
        "mode": mode, "configuration_snapshot": configuration, "repeat": repeat, "timeout_seconds": timeout,
        "generated_at": datetime.now(UTC).isoformat(), "summary": summarize(rows, prices=prices), "cases": rows,
    }


def summary_table(summary):
    lines = ["| Nhóm | PASS | FAIL | ERROR |", "|---|---:|---:|---:|"]
    for category, counts in summary["by_category"].items():
        lines.append(f"| {category} | {counts.get('PASS', 0)} | {counts.get('FAIL', 0)} | {counts.get('ERROR', 0)} |")
    lines.append(f"| Tổng | {summary['pass']} | {summary['fail']} | {summary['errors']} |")
    lines.extend([
        "",
        f"- Lượt có fallback Knowledge RAG do lỗi hoặc timeout: {summary['knowledge_rag_fallback_runs']}",
        f"- Lượt có fallback Few-shot RAG do lỗi hoặc timeout: {summary['few_shot_rag_fallback_runs']}",
    ])
    lines.extend(["", "| Metric | Giá trị | Số đúng / mẫu số |", "|---|---:|---:|"])
    for name, value in summary.items():
        if isinstance(value, dict) and "rate" in value:
            pct = f"{value['rate']:.2%}" if value["rate"] is not None else "—"
            lines.append(f"| {name} | {pct} | {value['hits']} / {value['total']} |")
    for name in ("p50_ms", "p95_ms"):
        value = summary["latency"][name]
        lines.append(f"| latency_{name} | {value:.2f} | {summary['latency']['count']} lượt |" if value is not None
                     else f"| latency_{name} | — | 0 lượt |")
    for name in ("average_token_usage", "estimated_cost_usd"):
        value = summary[name]
        formatted = "—" if value is None else f"{value:.6g}"
        lines.append(f"| {name} | {formatted} | {summary['runs_with_token_usage']} lượt có token |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("mock", "live"), default="mock")
    parser.add_argument("--case-id")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=90)
    parser.add_argument("--output", type=Path, help="Result JSON path; a sibling Markdown table is also written")
    parser.add_argument("--prices", type=Path, help="Optional JSON model → {input, output} USD per million tokens")
    parser.add_argument("--pricing-config", type=Path, help="Sourced USD rates for per-attempt cost telemetry")
    args = parser.parse_args(argv)
    if args.repeat < 1 or not 0 < args.timeout < float("inf"):
        parser.error("repeat and timeout must be positive and finite")
    if args.output and (args.output.suffix != ".json" or args.output.exists() or args.output.with_suffix(".md").exists()):
        parser.error("--output must be a new .json path with no existing sibling Markdown report")
    if args.mode == "live":
        settings = get_settings()
        if not args.output or settings.planner_llm != "openai" or not settings.openai_api_key:
            parser.error("live requires --output, PLANNER_LLM=openai and OPENAI_API_KEY")
    cases, digest = load_dataset()
    validate_labels(cases)
    selected = [case for case in cases if args.case_id is None or case["id"] == args.case_id]
    if not selected:
        parser.error(f"Unknown case ID: {args.case_id}")
    prices = None
    if args.prices:
        try:
            prices = json.loads(args.prices.read_text(encoding="utf-8"))
            if not all(
                set(price) == {"input", "output"}
                and all(type(value) in (float, int) and math.isfinite(value) and value >= 0 for value in price.values())
                for price in prices.values()
            ):
                raise ValueError("invalid price")
        except (OSError, TypeError, ValueError, AttributeError):
            parser.error("--prices requires finite nonnegative input and output prices per model")
    try:
        pricing = load_pricing(args.pricing_config)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        parser.error(f"Invalid pricing configuration: {exc}")
    repository = repository_snapshot()
    result = asyncio.run(run_suite(selected, args.mode, args.repeat, args.timeout, prices))
    result["dataset_sha256"] = digest
    attach_cost_report(result, pricing, repository)
    table = summary_table(result["summary"]) + cost_markdown(result)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        with args.output.with_suffix(".md").open("x", encoding="utf-8") as stream:
            stream.write(table)
        print(table, end="")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result["summary"]["errors"] else int(bool(result["summary"]["fail"]))


if __name__ == "__main__":
    raise SystemExit(main())
