"""Run Planner evaluations through the real ticket route without persisting tickets."""

import hashlib
import json
import os
from contextlib import ExitStack, contextmanager
from dataclasses import asdict
from inspect import signature
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from langsmith import tracing_context

from src.agents import planner
from src.agents.agentic_rag.knowledge_base import KNOWLEDGE_DIR
from src.agents.agentic_rag.planner_context import CONTEXT_BUDGET_BYTES, MAX_DOCUMENTS, RETRIEVAL_TIMEOUT_SECONDS
from src.agents.template_selector import DEFAULT_MANIFEST, TemplateSelector
from src.api import routes
from src.config import get_settings
from src.main import app
from src.models.schemas import TicketCreate
from src.services import ticket_adapters
from src.services.auth import bearer_headers

ROOT = Path(__file__).resolve().parents[1]
MANAGER_ID = "mgr_01"
RAG_FLAGS = (
    "PLANNER_RAG_ENABLED", "PLANNER_RAG_EXAMPLES", "PLANNER_RAG_MAX_PER_GROUP", "PLANNER_RAG_NON_READY_TOP1",
)
RUNTIME_FILES = (
    "src/models/schemas.py", "src/api/routes.py", "src/main.py", "src/config.py",
    "src/services/ticket_service.py", "src/services/ticket_adapters.py", "src/services/ticket_errors.py",
    "src/services/ticket_records.py", "src/services/ticket_insights.py", "src/services/llm.py", "src/services/executor.py",
    "src/agents/planner.py", "src/agents/planner_patterns.py", "src/agents/planner_models.py",
    "src/agents/planner_metrics.py", "src/agents/planner_channels.py", "src/agents/planner_periods.py",
    "src/agents/planner_validation.py", "src/agents/planner_guards/__init__.py",
    "src/agents/planner_guards/roas_gap_threshold.py", "src/agents/planner_guards/arithmetic.py", "src/agents/manager_amount.py", "src/agents/bare_periods.py", "src/agents/question_frames.py",
    "src/agents/planner_guards/forecast.py", "src/agents/planner_guards/vague_criterion.py",
    "src/agents/planner_guards/lexicon.py", "catalog/guard_lexicon.yaml", "src/agents/plan_builder.py", "src/agents/capability_registry.py",
    "src/agents/query_registry.py", "src/agents/agentic_rag/planner_context.py",
    "src/agents/agentic_rag/knowledge_base.py", "src/agents/example_retriever.py",
    "src/agents/planner_examples.yaml", "prompts/planner.md",
)


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def runtime_snapshot(*, mode="live", flag_overrides=None) -> dict:
    """Snapshot effective evaluator inputs without serializing credentials or DSNs."""
    settings = get_settings()
    user = routes.USERS[MANAGER_ID]
    scope = ticket_adapters._knowledge_scope(user)
    return {
        "entrypoint": "POST /api/v1/tickets",
        "input_defaults": TicketCreate(question="snapshot").model_dump(mode="json", exclude={"question"}),
        "principal": {
            "id": user.user_id, "role": user.role, "execution_domains": sorted(user.domains),
            "knowledge_domains": sorted(scope.domains) if scope else [],
        },
        "mode": mode,
        "app_env": settings.app_env,
        "planner_llm": settings.planner_llm,
        "model": settings.model_classify,
        "llm_max_tokens": settings.llm_max_tokens,
        "llm_daily_cap": settings.llm_daily_cap,
        "classifier_attempt_limit": signature(planner.run_classifier).parameters["max_attempts"].default,
        "max_rows_scanned": signature(ticket_adapters.LlmPlanner).parameters["max_rows_scanned"].default,
        "flags": {key: os.getenv(key) for key in RAG_FLAGS},
        "flag_overrides": dict(flag_overrides or {}),
        "retrieval": {
            "knowledge_enabled": os.getenv("PLANNER_RAG_ENABLED") == "1",
            "context_budget_bytes": CONTEXT_BUDGET_BYTES,
            "max_documents": MAX_DOCUMENTS,
            "knowledge_timeout_seconds": RETRIEVAL_TIMEOUT_SECONDS,
            "examples_enabled": planner._rag_enabled(),
            "examples_max_per_group": planner._rag_max_per_group(),
            "examples_non_ready_top_only": planner._rag_non_ready_top_only(),
        },
        "runtime_files_sha256": {name: _digest(ROOT / name) for name in RUNTIME_FILES},
        "knowledge_files_sha256": {path.name: _digest(path) for path in sorted(KNOWLEDGE_DIR.glob("*.yaml"))},
        "template_files_sha256": {
            str(path.relative_to(ROOT).as_posix()): _digest(path)
            for path in (DEFAULT_MANIFEST, *(ROOT / item.sql_file for item in TemplateSelector().manifest.templates))
        },
        "operational_differences": {
            "transport": "in_process_asgi",
            "ticket_repository": "isolated_memory",
            "quota_store": "process_memory_without_runtime_lifespan",
            "external_tracing": "disabled",
        },
    }


def assert_runtime_compatible(reference: dict, actual: dict) -> None:
    """Fail before provider calls when runtime inputs or assets have drifted."""
    fields = (
        "entrypoint", "input_defaults", "principal", "app_env", "planner_llm", "model",
        "llm_max_tokens", "llm_daily_cap", "classifier_attempt_limit", "max_rows_scanned", "flags",
        "retrieval", "runtime_files_sha256", "knowledge_files_sha256", "template_files_sha256",
    )
    drift = [
        field for field in fields
        if field not in reference or field not in actual or reference[field] != actual[field]
    ]
    if drift:
        raise ValueError(f"Evaluator/runtime configuration drift: {', '.join(drift)}")


@contextmanager
def override_rag_flags(overrides: dict[str, str]):
    if overrides.keys() - set(RAG_FLAGS):
        raise ValueError("Only Planner RAG flags can be overridden")
    previous = {key: os.getenv(key) for key in overrides}
    with patch.dict(os.environ, overrides):
        yield {"before": previous, "applied": dict(overrides)}


# Key trong trace giữ object Python (không ghi thẳng vào report JSON); script đọc rồi bỏ chúng khỏi `runtime`.
RAW_TRACE_KEYS = frozenset({"planner_run", "builder_result", "errors", "proposal_builder_result", "proposal_errors"})


async def run_runtime_case(
    payload: dict, *, llm=None, knowledge_scope=None, knowledge_retriever=None, validator=None, max_rows_scanned=None,
    read_gate1_plan=False, continue_ticket=None, connector=None, insight_llm=None, enable_insights=False,
    question_frames=False,
):
    """Use runtime dependencies, with serial evaluator-only hooks for stage observations."""
    trace = {
        "calls": [], "retrieval": None, "planner_run": None, "builder_result": None, "errors": [],
        # #120: LlmPlanner.plan build lần 2 cho ứng viên đề xuất; tách riêng để builder_result luôn là lần build gốc.
        "proposal_builder_result": None, "proposal_errors": [],
        "overrides": {
            "llm": "fixture" if llm is not None else None,
            "knowledge_scope": (
                {"role": knowledge_scope.role, "domains": sorted(knowledge_scope.domains)}
                if knowledge_scope is not None else None
            ),
            "knowledge_retriever": type(knowledge_retriever).__name__ if knowledge_retriever is not None else None,
            "validator": type(validator).__name__ if validator is not None else None,
            "max_rows_scanned": max_rows_scanned,
        },
    }
    analyze = ticket_adapters.analyze_ticket
    build = ticket_adapters.build_query_plan
    classify = planner.run_classifier
    provider = planner.get_llm

    async def observe_analysis(ticket, **kwargs):
        if knowledge_scope is not None:
            kwargs["knowledge_scope"] = knowledge_scope
        if knowledge_retriever is not None:
            kwargs["knowledge_retriever"] = knowledge_retriever
        scope = kwargs.get("knowledge_scope")
        trace["knowledge_scope"] = {"role": scope.role, "domains": sorted(scope.domains)} if scope else None
        started = perf_counter()
        try:
            result = await analyze(ticket, **kwargs, observe_retrieval=lambda value: trace.update(retrieval=asdict(value)))
        except Exception as exc:
            trace["errors"].append(exc)
            raise
        finally:
            trace["planner_ms"] = (perf_counter() - started) * 1000
        trace["planner_run"] = result
        return result

    def observe_build(analysis, **kwargs):
        # Lần 1 = build gốc → builder_*; lần 2 (nếu có) = ứng viên proposal #120 → proposal_builder_*.
        # Lỗi lần 2 vào proposal_errors: LlmPlanner._propose bắt PlanBuildError và giữ câu hỏi lại cũ.
        prefix = "proposal_builder" if "builder_ms" in trace else "builder"
        errors = trace["proposal_errors"] if prefix == "proposal_builder" else trace["errors"]
        if validator is not None:
            kwargs["validator"] = validator
        if max_rows_scanned is not None:
            kwargs["max_rows_scanned"] = max_rows_scanned
        trace["validator"] = type(kwargs["validator"]).__name__
        trace["max_rows_scanned"] = kwargs["max_rows_scanned"]
        started = perf_counter()
        try:
            result = build(analysis, **kwargs)
        except Exception as exc:
            errors.append(exc)
            raise
        finally:
            trace[f"{prefix}_ms"] = (perf_counter() - started) * 1000
        trace[f"{prefix}_result"] = result
        return result

    async def observe_classifier(messages, runnable, decode, **kwargs):
        verification = getattr(decode, "__self__", None) is planner.MetricVerification
        call = {
            "stage": "verifier" if verification else "classifier",
            "payload": json.loads(messages[1].content),
            "system_sha256": hashlib.sha256(messages[0].content.encode("utf-8")).hexdigest(),
            "max_attempts": kwargs.get("max_attempts", signature(classify).parameters["max_attempts"].default),
            "responses": [],
        }
        trace["calls"].append(call)

        def observe_response(content, seconds):
            call["responses"].append({"raw": content, "provider_ms": seconds * 1000})

        try:
            result = await classify(messages, runnable, decode, **{**kwargs, "observe_response": observe_response})
        except planner.PlannerError as exc:
            call["attempts"] = exc.attempts
            call["error"] = str(exc)
            raise
        call["attempts"] = result[1]
        return result

    def observe_provider(task, **kwargs):
        model = provider(task, **kwargs)
        trace["calls"][-1]["provider"] = {
            "task": task, "model": getattr(model, "model_name", None),
            "temperature": getattr(model, "temperature", None),
            "max_tokens": getattr(model, "max_tokens", None), "sdk_max_retries": kwargs.get("max_retries"),
        }
        return model

    store = routes.InMemoryTicketRepository()
    overrides = {routes.get_ticket_repository: lambda: store}
    if llm is not None:
        overrides[routes.get_planner_llm] = lambda: llm
    if connector is not None:
        overrides[routes.get_connector] = lambda: connector
    # Cờ của catalog/flags.yaml: flag() đọc env mỗi lần gọi → patch env trong lúc chạy case.
    # Eval đo LLM: khung câu mà bật thì lượt lặp thứ 2 đọc lại lượt 1, câu FLAKY sẽ trông như PASS.
    flag_env = {"PLANNER_QUESTION_FRAMES": "1" if question_frames else "0"}
    if enable_insights or (continue_ticket is not None and llm is not None):
        if enable_insights:
            flag_env["BUSINESS_INSIGHTS_ENABLED"] = "1"
        if llm is not None:
            flag_env["DASHBOARD_LLM"] = "0"
    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, flag_env))
        if insight_llm is not None:
            service = routes.BusinessInsightService
            stack.enter_context(patch.object(
                routes, "BusinessInsightService", lambda *, timeout, stub: service(timeout=timeout, llm=insight_llm),
            ))
        stack.enter_context(patch.dict(app.dependency_overrides, overrides))
        stack.enter_context(patch.object(ticket_adapters, "analyze_ticket", observe_analysis))
        stack.enter_context(patch.object(ticket_adapters, "build_query_plan", observe_build))
        stack.enter_context(patch.object(planner, "run_classifier", observe_classifier))
        stack.enter_context(patch.object(planner, "get_llm", observe_provider))
        stack.enter_context(tracing_context(enabled=False))
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://evaluator") as client:
            started = perf_counter()
            response = await client.post(
                "/api/v1/tickets", json=payload, headers=bearer_headers(MANAGER_ID),
            )
            trace["http_status"] = response.status_code
            trace["response"] = response.json()
            if read_gate1_plan and response.is_success:
                ticket_id = trace["response"]["ticket"]["ticket_id"]
                plan_response = await client.get(
                    f"/api/v1/tickets/{ticket_id}/plan", headers=bearer_headers("ana_all"),
                )
                trace["plan_http_status"] = plan_response.status_code
                trace["plan_response"] = plan_response.json()
            if continue_ticket is not None:
                trace["create_ms"] = (perf_counter() - started) * 1000
                await continue_ticket(client, trace)
    return trace


if __name__ == "__main__":
    print(json.dumps(runtime_snapshot(), indent=2))
