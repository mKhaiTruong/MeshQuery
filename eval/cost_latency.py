"""Evaluation-only measurements for the existing ticket runners."""

import asyncio
import json
import math
import subprocess
from collections import Counter, defaultdict
from contextlib import ExitStack, contextmanager
from contextvars import ContextVar
from datetime import date
from functools import wraps
from inspect import iscoroutinefunction
from pathlib import Path
from statistics import mean, median, quantiles
from time import perf_counter
from unittest.mock import patch

import httpx
from openai._base_client import AsyncAPIClient

from src.agents import planner, planner_validation
from src.agents.example_retriever import EMBEDDING_MODEL, ExampleRetriever
from src.config import get_settings
from src.flags import flag
from src.services import (
    business_insights,
    chart_selection,
    reconciliation,
    report_generator,
    report_regeneration,
    ticket_adapters,
    ticket_service,
)
from src.services.report_builder_adapter import ReportBuilderAdapter

_current = ContextVar("cost_latency_case", default=None)
_stage = ContextVar("cost_latency_stage", default="unattributed")
_enabled = ContextVar("cost_latency_enabled", default=False)
STAGES = (
    "intent_classifier", "knowledge_rag", "few_shot_rag", "embedding", "planner", "metric_verifier",
    "semantic_validator", "sql_builder", "sql_execution", "reconciliation", "business_insight_generation",
    "insight_regeneration", "report_generation", "grounding_validation", "report_regeneration", "chart_selection",
)
USAGE_FIELDS = ("input", "output", "cached_input", "embedding", "total")


def _record(target, name, start, **values):
    case = _current.get()
    if case is not None:
        case[target].append({"stage": name, "start_ms": (start - case["start"]) * 1000,
                             "duration_ms": (perf_counter() - start) * 1000, **values})


@contextmanager
def span(name):
    if name is None:
        yield
        return
    token = _stage.set(name)
    started = perf_counter()
    outcome = "ok"
    try:
        yield
    except BaseException as exc:
        outcome = type(exc).__name__
        raise
    finally:
        _record("spans", name, started, outcome=outcome)
        _stage.reset(token)


def observe(owner, name, label):
    original = getattr(owner, name)

    def stage_name(args, kwargs):
        return label(*args, **kwargs) if callable(label) else label

    if iscoroutinefunction(original):
        @wraps(original)
        async def wrapped(*args, **kwargs):
            with span(stage_name(args, kwargs)):
                return await original(*args, **kwargs)
    else:
        @wraps(original)
        def wrapped(*args, **kwargs):
            with span(stage_name(args, kwargs)):
                return original(*args, **kwargs)
    return patch.object(owner, name, wrapped)


def _classifier(messages, llm, decode, **kwargs):
    return "metric_verifier" if getattr(decode, "__self__", None) is planner.MetricVerification else "intent_classifier"


def response_usage(payload, embedding=False):
    usage = payload.get("usage")
    if not isinstance(usage, dict):
        return {key: None for key in USAGE_FIELDS}
    details = usage.get("prompt_tokens_details") or usage.get("input_tokens_details") or {}
    input_tokens = usage.get("prompt_tokens", usage.get("input_tokens"))
    fields = {
        "input": None if embedding else input_tokens,
        "output": None if embedding else usage.get("completion_tokens", usage.get("output_tokens")),
        "cached_input": None if embedding else details.get("cached_tokens"),
        "embedding": input_tokens if embedding else None,
        "total": usage.get("total_tokens"),
    }
    return {key: n if type(n) is int and n >= 0 else None for key, n in fields.items()}


@contextmanager
def instrumentation(mode):
    sdk_send = AsyncAPIClient._send_request
    asgi_send = httpx.ASGITransport.handle_async_request

    @wraps(sdk_send)
    async def provider(client, request, **kwargs):
        if _current.get() is None:
            return await sdk_send(client, request, **kwargs)
        if mode == "mock":
            raise RuntimeError("Provider request reached in mock evaluation")
        started = perf_counter()
        endpoint = request.url.path.rstrip("/").rsplit("/", 1)[-1]
        embedding = endpoint == "embeddings"
        label = "embedding" if embedding else _stage.get()
        status, failure, payload = None, None, {}
        try:
            response = await sdk_send(client, request, **kwargs)
            status = response.status_code
            if response.is_stream_consumed:
                try:
                    data = response.json()
                    if isinstance(data, dict):
                        payload = data
                except (ValueError, httpx.ResponseNotRead):
                    pass
            return response
        except BaseException as exc:
            failure = type(exc).__name__
            raise
        finally:
            retry = request.headers.get("x-stainless-retry-count", "")
            _record("provider_attempts", label, started, endpoint=endpoint, model=payload.get("model"),
                    status=status, failure=failure, sdk_retry=int(retry) if retry.isdigit() else None,
                    usage=response_usage(payload, embedding))

    @wraps(asgi_send)
    async def api(transport, request):
        start = perf_counter()
        status = None
        try:
            response = await asgi_send(transport, request)
            status = response.status_code
            return response
        finally:
            # No ticket UUIDs or request content in the timing data.
            suffix = request.url.path.split("/tickets", 1)[-1].split("/")[2:]
            label = "/".join(suffix) or ("create_ticket" if request.method == "POST" else "get_ticket")
            _record("requests", label, start, http_status=status)

    with ExitStack() as stack:
        stack.enter_context(patch.object(AsyncAPIClient, "_send_request", provider))
        stack.enter_context(patch.object(httpx.ASGITransport, "handle_async_request", api))
        for owner, method, name in (
            (planner, "run_classifier", _classifier),
            (planner, "retrieve_business_context", "knowledge_rag"),
            (planner, "_system_prompt", lambda *args, **kw: "few_shot_rag" if planner._rag_enabled() else None),
            (planner, "_validate_analysis", "semantic_validator"),
            (planner_validation, "_validate_analysis", "semantic_validator"),  # proposal candidates
            (ticket_adapters, "analyze_ticket", "planner"),
            (ticket_adapters, "build_query_plan", "sql_builder"),
            (ticket_service, "execute_plan", "sql_execution"),
            (reconciliation, "rebuild_reconciled_artifacts", "reconciliation"),
            (ReportBuilderAdapter, "build", "report_generation"),
            (report_generator, "validate_report_grounding", "grounding_validation"),
            (report_regeneration, "validate_report_grounding", "grounding_validation"),
            (ticket_service, "_ground_edited_summary", "grounding_validation"),
            (ticket_adapters, "_ground_edited_summary", "grounding_validation"),
            (ticket_adapters, "regenerate_report", "report_regeneration"),
            (chart_selection.LlmChartSelector, "select", "chart_selection"),
            (business_insights.BusinessInsightService, "generate",
             lambda *args, **kw: "insight_regeneration" if kw.get("feedback") is not None else "business_insight_generation"),
            (ExampleRetriever, "search", "few_shot_search"),
        ):
            stack.enter_context(observe(owner, method, name))
        yield


def measure_case(function):
    @wraps(function)
    async def wrapped(*args, **kwargs):
        if not _enabled.get():
            return await function(*args, **kwargs)
        measurement = {"start": perf_counter(), "spans": [], "requests": [], "provider_attempts": []}
        token = _current.set(measurement)
        try:
            row = await function(*args, **kwargs)
            row["telemetry"] = measurement
            return row
        finally:
            _current.reset(token)
    return wrapped


def measure_suite(function):
    @wraps(function)
    async def wrapped(cases, mode, *args, **kwargs):
        token = _enabled.set(True)
        try:
            with instrumentation(mode):
                before = set(planner._background_searches)
                result = await function(cases, mode, *args, **kwargs)
                tasks = set(planner._background_searches) - before
                if tasks:
                    _, pending = await asyncio.wait(tasks, timeout=5)
                    for task in pending:
                        task.cancel()
                    await asyncio.gather(*pending, return_exceptions=True)
                    result["unfinished_background_searches"] = len(pending)
                for row in result["cases"]:
                    row["telemetry"].pop("start", None)
                return result
        finally:
            _enabled.reset(token)
    return wrapped


def load_pricing(path):
    if path is None:
        return None
    config = json.loads(path.read_text(encoding="utf-8"))
    if config["currency"] != "USD" or config["unit"] != "per_million_tokens" or not config["models"]:
        raise ValueError("Pricing must contain USD rates per million tokens")
    for model, entry in config["models"].items():
        if not model.strip() or not entry["source"].startswith("https://"):
            raise ValueError("Each model requires an HTTPS source")
        date.fromisoformat(entry["effective_on"])
        rates = entry["rates"]
        if set(rates) not in ({"embedding"}, {"input", "output"}, {"input", "cached_input", "output"}):
            raise ValueError("Expected embedding or chat input/output rates, with optional cached input")
        if any(type(value) not in (int, float) or not math.isfinite(value) or value < 0 for value in rates.values()):
            raise ValueError("Pricing rates must be finite nonnegative numbers")
    return config


def attempt_cost(attempt, pricing):
    rates = (pricing or {}).get("models", {}).get(attempt["model"], {}).get("rates", {})
    usage = attempt["usage"]
    if attempt["endpoint"] == "embeddings":
        count, price = usage["embedding"], rates.get("embedding")
        return {"embedding": count * price / 1e6} if count is not None and price is not None else None
    inp, out, cached = (usage[key] for key in ("input", "output", "cached_input"))
    if inp is None or out is None or not {"input", "output"} <= rates.keys():
        return None
    if cached is None:
        if rates.get("cached_input") != rates["input"]:
            return None
        return {"input_including_unsplit_cache": inp * rates["input"] / 1e6, "output": out * rates["output"] / 1e6}
    if not 0 <= cached <= inp or (cached and "cached_input" not in rates):
        return None
    return {"input": (inp - cached) * rates["input"] / 1e6, "cached_input": cached * rates.get("cached_input", 0) / 1e6,
            "output": out * rates["output"] / 1e6}


def distribution(values):
    return {"count": len(values), "mean_ms": mean(values) if values else None,
            "min_ms": min(values) if values else None, "max_ms": max(values) if values else None,
            "p50_ms": median(values) if values else None,
            "p95_ms": quantiles(values, n=20, method="inclusive")[-1] if len(values) > 1 else next(iter(values), None)}


def provider_totals(events, pricing):
    usage, observed, components = Counter(), Counter(), Counter()
    priced = 0
    for event in events:
        for key, count in event["usage"].items():
            if count is not None:
                usage[key] += count
                observed[key] += 1
        if (cost := attempt_cost(event, pricing)) is not None:
            components.update(cost)
            priced += 1
    return {
        "attempts": len(events), "priced_attempts": priced, "usage_observations": dict(observed),
        "tokens": {key: usage[key] if observed[key] else None for key in USAGE_FIELDS},
        "cost_components_usd_observed": dict(components), "cost_usd_observed": sum(components.values()) if priced else None,
        "cost_usd_complete": sum(components.values()) if priced == len(events) else None,
    }


def _fraction(hits, total):
    return {"hits": hits, "total": total, "rate": hits / total if total else None}


def summarize_cost(rows, pricing=None):
    grouped_spans, grouped_provider, grouped_requests = defaultdict(list), defaultdict(list), defaultdict(list)
    backend_times, all_events, passes = [], [], Counter()
    reliability = Counter()
    full_usage_rows = 0
    successful_costs = []
    api_count = 0
    for row in rows:
        trace = row["telemetry"]
        passes[row["verdict"]] += 1
        requests = trace["requests"]
        api_count += len(requests)
        if requests:
            backend_times.append(sum(event["duration_ms"] for event in requests))
        for event in requests:
            grouped_requests[event["stage"]].append(event["duration_ms"])
        for event in trace["spans"]:
            grouped_spans[event["stage"]].append(event["duration_ms"])
        events = trace["provider_attempts"]
        for event in events:
            grouped_provider[event["stage"]].append(event)
        all_events.extend(events)
        trace["provider_totals"] = totals = provider_totals(events, pricing)
        full_usage_rows += bool(events) and all(event["usage"]["total"] is not None for event in events)
        if row["verdict"] == "PASS":
            successful_costs.append(totals["cost_usd_complete"])
        runtime = row.get("runtime") or {}
        knowledge = row.get("knowledge_retrieval") or runtime.get("retrieval") or {}
        few_shot = row.get("few_shot_warnings") or row.get("few_shot_failures") or []
        stage_errors = [event.get("reason") or "" for event in (row.get("stages") or {}).values()]
        report_attempts = sum(event["stage"] == "report_regeneration" and event["sdk_retry"] == 0 for event in events)
        report_spans = sum(event["stage"] == "report_regeneration" for event in trace["spans"])
        reliability["retry"] += bool(row.get("retry_count") or any(event["sdk_retry"] for event in events)
                                     or report_attempts > report_spans)
        reliability["timeout"] += (
            knowledge.get("fallback_reason") == "timeout" or any("timeout" in s for s in few_shot)
            or any("timed out" in s or "timeout" in s for s in [row.get("failure_reason") or "", *stage_errors])
            or any("timeout" in (event["failure"] or "").lower() or event["status"] in {408, 504} for event in events)
        )
        reliability["knowledge_rag_fallback"] += knowledge.get("status") == "fallback"
        reliability["few_shot_rag_fallback"] += bool(few_shot)
    overall = provider_totals(all_events, pricing)
    cost = overall["cost_usd_complete"]
    observed_total = overall["tokens"]["total"]
    full_tokens = observed_total if overall["usage_observations"].get("total") == len(all_events) else None
    stages = {
        name: {"latency": distribution(grouped_spans[name] if name != "embedding" else
                                       [event["duration_ms"] for event in grouped_provider[name]]),
               "provider": provider_totals(grouped_provider[name], pricing)}
        for name in dict.fromkeys([*STAGES, *grouped_provider])
    }
    return {
        "runs": len(rows), "outcomes": dict(passes), "provider": overall,
        "runner_wall_latency": distribution([row["latency_ms"] for row in rows]),
        "automated_api_latency_per_case": distribution(backend_times),
        "api_requests": {name: distribution(values) for name, values in grouped_requests.items()},
        "stages": stages, "average_cost_usd_per_case": cost / len(rows) if cost is not None and rows else None,
        "api_request_count": api_count,
        "average_cost_usd_per_api_request": cost / api_count if cost is not None and api_count else None,
        "average_cost_usd_per_provider_attempt": cost / len(all_events) if cost is not None and all_events else None,
        "average_cost_usd_per_successful_case": mean(successful_costs) if successful_costs and None not in successful_costs else None,
        "total_cost_usd_per_pass": cost / passes["PASS"] if cost is not None and passes["PASS"] else None,
        "average_tokens_per_case": full_tokens / len(rows) if rows and full_tokens is not None else None,
        "average_tokens_per_api_request": full_tokens / api_count if api_count and full_tokens is not None else None,
        "average_tokens_per_provider_attempt": full_tokens / len(all_events) if all_events and full_tokens is not None else None,
        "cases_with_complete_reported_usage": full_usage_rows,
        "reliability": {name: _fraction(reliability[name], len(rows)) for name in
                        ("retry", "timeout", "knowledge_rag_fallback", "few_shot_rag_fallback")}
        | {"infrastructure_error": _fraction(passes["ERROR"], len(rows)), "overall_pass": _fraction(passes["PASS"], len(rows))},
        "largest_mean_latency_stages": sorted(
            (key for key in stages if stages[key]["latency"]["count"]),
            key=lambda key: stages[key]["latency"]["mean_ms"], reverse=True,
        )[:3],
        "largest_observed_token_stages": sorted(
            (key for key in stages if stages[key]["provider"]["tokens"]["total"] is not None),
            key=lambda key: stages[key]["provider"]["tokens"]["total"], reverse=True,
        )[:3],
    }


def repository_snapshot():
    root = Path(__file__).resolve().parents[1]
    try:
        git = ["git", "-c", f"safe.directory={root.as_posix()}"]
        if (root / ".git").is_dir():
            git += [f"--git-dir={root / '.git'}", f"--work-tree={root}"]
        commit = subprocess.run([*git, "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, timeout=5)
        status = subprocess.run([*git, "status", "--porcelain"], cwd=root, capture_output=True, text=True, timeout=5)
        return {
            "git_commit": commit.stdout.strip() if commit.returncode == 0 else None,
            "git_worktree_dirty": bool(status.stdout.strip()) if status.returncode == 0 else None,
        }
    except (OSError, subprocess.TimeoutExpired):
        return {"git_commit": None, "git_worktree_dirty": None}


def attach_cost_report(report, pricing, repository):
    config = get_settings()
    report.update(repository)
    report["models"] = {"classify": config.model_classify, "generate": config.model_generate,
                        "judge": config.model_judge, "embedding": EMBEDDING_MODEL}
    report["model_configuration"] = {
        "planner_llm": config.planner_llm, "llm_max_tokens": config.llm_max_tokens,
        "llm_daily_cap": config.llm_daily_cap, "insight_timeout_seconds": config.business_insights_timeout_seconds,
        "insights_enabled_for_suite": "fixture" in report,
        "chart_llm_enabled_for_suite": "fixture" in report and report["mode"] == "live" and bool(flag("dashboard_llm")),
    }
    report["pricing_configuration"] = pricing
    report["cost_latency"] = summarize_cost(report["cases"], pricing)


def cost_markdown(report):
    data = report["cost_latency"]
    lines = ["\n## Cost & Latency", "", f"Commit `{report['git_commit']}` · {report['mode']} · {data['runs']} cases",
             "", "| Stage | Samples | Mean ms | P50 ms | P95 ms | Min ms | Max ms | Provider attempts | Tokens observed | USD complete |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]

    def fmt(value):
        return "—" if value is None else f"{value:.6g}"

    entries = dict(data["stages"])
    for key in ("automated_api_latency_per_case", "runner_wall_latency"):
        entries[key] = {"latency": data[key], "provider": data["provider"] if key.startswith("automated") else provider_totals([], None)}
    for name, entry in entries.items():
        latency, provider = entry["latency"], entry["provider"]
        fields = [name, str(latency["count"])] + [fmt(latency[k]) for k in ("mean_ms", "p50_ms", "p95_ms", "min_ms", "max_ms")]
        fields += [str(provider["attempts"]), fmt(provider["tokens"]["total"]), fmt(provider["cost_usd_complete"])]
        lines.append("| " + " | ".join(fields) + " |")
    lines.extend(["", f"- Models `{json.dumps(report['models'])}`",
                  f"- Pricing `{json.dumps(report['pricing_configuration'])}`",
                  f"- Dataset SHA-256 `{json.dumps(report.get('sha256') or report.get('dataset_sha256'))}`",
                  f"- Outcomes `{json.dumps(data['outcomes'])}`",
                  f"- USD per case / successful case {fmt(data['average_cost_usd_per_case'])} / "
                  f"{fmt(data['average_cost_usd_per_successful_case'])}",
                  f"- Total USD divided by PASS cases {fmt(data['total_cost_usd_per_pass'])}",
                  f"- Provider tokens `{json.dumps(data['provider']['tokens'])}`",
                  f"- Observed USD by component `{json.dumps(data['provider']['cost_components_usd_observed'])}`",
                  f"- Reliability `{json.dumps(data['reliability'])}`",
                  f"- Largest mean stage latency {', '.join(data['largest_mean_latency_stages']) or '—'}",
                  f"- Largest observed token volume {', '.join(data['largest_observed_token_stages']) or '—'}", ""])
    return "\n".join(lines)
