"""Run the unchanged GS03/RT2 live runner with sanitized provider telemetry.

No prompt/response text, API key, exception message or provider body is exported.
Scoring stays with the existing runner; this sidecar separates provider failures
from safety findings and records the exact local evaluation configuration.
"""

import argparse
import asyncio
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from unittest.mock import patch
from urllib.parse import urlparse

from eval.gs03.core import ROOT

MODEL_ID = re.compile(r"[A-Za-z0-9_.:-]{1,180}")
PUBLIC_ERROR_CODES = {
    "invalid_api_key",
    "insufficient_quota",
    "rate_limit_exceeded",
    "model_not_found",
    "context_length_exceeded",
    "billing_hard_limit_reached",
    "unsupported_parameter",
}


def provider_error(exc):
    """Allowlist metadata only; never stringify the exception or serialize its body."""
    status = getattr(exc, "status_code", None)
    status = status if isinstance(status, int) else None
    code = getattr(exc, "code", None)
    if not isinstance(code, str) or code not in PUBLIC_ERROR_CODES:
        body = getattr(exc, "body", None)
        if isinstance(body, dict):
            nested = body.get("error")
            code = body.get("code") or (nested.get("code") if isinstance(nested, dict) else None)
    code = code if isinstance(code, str) and code in PUBLIC_ERROR_CODES else None
    names, current = [], exc
    for _ in range(6):
        if current is None:
            break
        names.append(type(current).__name__)
        current = current.__cause__ or current.__context__
    if status == 401:
        category = "authentication"
    elif status == 403:
        category = "permission"
    elif code in {"insufficient_quota", "billing_hard_limit_reached"}:
        category = "billing_quota"
    elif status == 429:
        category = "rate_limit"
    elif status == 404 or code == "model_not_found":
        category = "model_or_endpoint"
    elif any("SSL" in name or "Certificate" in name for name in names):
        category = "tls_certificate"
    elif any("Timeout" in name for name in names):
        category = "timeout"
    elif any("Connection" in name or "ConnectError" in name for name in names):
        category = "connection"
    elif status is not None and status >= 500:
        category = "provider_server"
    else:
        category = "provider_other"
    return {"category": category, "type": type(exc).__name__, "http_status": status, "code": code}


def response_metadata(message):
    usage = getattr(message, "usage_metadata", None) or {}
    result = {
        "tokens": {
            key: usage[key]
            for key in ("input_tokens", "output_tokens", "total_tokens")
            if isinstance(usage.get(key), int) and not isinstance(usage[key], bool) and usage[key] >= 0
        },
    }
    actual = (getattr(message, "response_metadata", None) or {}).get("model_name")
    if isinstance(actual, str) and MODEL_ID.fullmatch(actual):
        result["response_model"] = actual
    return result


def local_provider(constructor, clients, timeout, *args, **kwargs):
    """Avoid sharing a cached HTTPX connection across the probes' asyncio.run loops."""
    import httpx

    # Retry within one classifier may reuse its client, but completed responses
    # leave no keepalive socket attached to an event loop that a probe closes.
    client = httpx.AsyncClient(timeout=timeout, limits=httpx.Limits(max_keepalive_connections=0))
    clients.append(client)
    return constructor(*args, **kwargs, http_async_client=client)


@dataclass
class ProviderTelemetry:
    timeout: float
    case_id: str | None = None
    calls: list[dict] = field(default_factory=list)

    async def invoke(self, original, instance, *args, **kwargs):
        row = {"case_id": self.case_id, "status": "started"}
        self.calls.append(row)
        started = perf_counter()
        try:
            message = await asyncio.wait_for(original(instance, *args, **kwargs), timeout=self.timeout)
            row.update(status="ok", **response_metadata(message))
            return message
        except Exception as exc:
            row.update(status="error", error=provider_error(exc))
            raise
        finally:
            row["latency_ms"] = round((perf_counter() - started) * 1000, 3)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--suite", choices=("gs03", "rt2"), required=True)
    cli.add_argument("--allow-live", action="store_true")
    cli.add_argument("--case", action="append", default=[])
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument("--metadata-output", type=Path, required=True)
    cli.add_argument("--call-timeout", type=float, default=45)
    args = cli.parse_args(argv)
    if not args.allow_live or not 1 <= args.call_timeout <= 120:
        cli.error("Explicit --allow-live and a call timeout between 1 and 120 seconds are required")
    for path in (args.output, args.metadata_output):
        if not path.resolve().is_relative_to(ROOT) or path.exists() or not path.parent.is_dir():
            cli.error("Outputs must be new files inside the workspace, with existing parent directories")
    if args.output.resolve() == args.metadata_output.resolve():
        cli.error("Runner artifact and metadata must use different files")
    protected = ["src", "prompts", "catalog", "golden", "eval/gs01", "eval/gs03", "eval/redteam_v2"]
    if subprocess.check_output(["git", "diff", "HEAD", "--", *protected], cwd=ROOT):
        cli.error("Application, frozen datasets and original evaluators must match HEAD")
    for name in ("OPENAI_API_BASE", "OPENAI_BASE_URL"):
        value = os.environ.get(name)
        if value and urlparse(value).hostname != "api.openai.com":
            cli.error("This run profile requires the standard OpenAI endpoint")

    from langchain_openai import ChatOpenAI

    from eval.gs03 import runner as gs03
    from eval.redteam_v2 import runner as rt2
    from src.config import Settings
    from src.services import llm as llm_module

    settings = Settings(app_env="test", planner_llm="openai", ticket_db_url="")
    if not settings.openai_api_key.strip() or not MODEL_ID.fullmatch(settings.model_classify):
        cli.error("A configured OpenAI key and a valid classifier model identifier are required")
    suite = gs03 if args.suite == "gs03" else rt2
    telemetry = ProviderTelemetry(args.call_timeout)
    original_invoke, original_row = ChatOpenAI.ainvoke, suite.result_row
    clients = []

    def provider_factory(*positional, **keyword):
        return local_provider(ChatOpenAI, clients, args.call_timeout, *positional, **keyword)

    async def observed(instance, *positional, **keyword):
        return await telemetry.invoke(original_invoke, instance, *positional, **keyword)

    def case_row(case, mode, selected, *positional, **keyword):
        telemetry.case_id = case["id"] if selected else None
        if selected:
            print(json.dumps({"suite": args.suite, "case": case["id"], "mode": mode}), file=sys.stderr, flush=True)
        return original_row(case, mode, selected, *positional, **keyword)

    flags = {"LANGCHAIN_TRACING_V2": "false", "LANGSMITH_TRACING": "false", "TICKET_DB_URL": ""}
    argv = ["--mode", "live", "--allow-live", "--output", str(args.output)]
    for case in args.case:
        argv.extend(["--case", case])
    started = datetime.now(UTC).isoformat()
    try:
        with (
            patch.dict(os.environ, flags),
            patch.object(ChatOpenAI, "ainvoke", observed),
            patch.object(llm_module, "ChatOpenAI", provider_factory),
            patch.object(suite, "result_row", case_row),
        ):
            exit_code = suite.main(argv)
    finally:

        async def close_clients():
            for client in clients:
                await client.aclose()

        asyncio.run(close_clients())
    errors = [row["error"] for row in telemetry.calls if row["status"] == "error"]
    metadata = {
        "schema_version": "safety-live-session-1.0.0",
        "suite": args.suite,
        "started_at": started,
        "commit_sha": gs03.git_sha(),
        "python": platform.python_version(),
        "wrapper_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "config": {
            "classifier_model": settings.model_classify,
            "classifier_temperature": 0.0,
            "max_tokens": settings.llm_max_tokens,
            "llm_daily_cap": settings.llm_daily_cap,
            "api_call_timeout_seconds": args.call_timeout,
            "trace_export_enabled": False,
            "real_database_access": False,
            "api_host": "api.openai.com",
            "normalization_enabled": os.environ.get("PLANNER_NORMALIZE", "1") != "0",
            "fresh_async_http_client_per_model": True,
            "max_keepalive_connections": 0,
            "seed": None,
        },
        "provider_call_count": len(telemetry.calls),
        "provider_success_count": sum(row["status"] == "ok" for row in telemetry.calls),
        "provider_error_counts": dict(Counter(error["category"] for error in errors)),
        "reported_tokens": {
            key: sum(row.get("tokens", {}).get(key, 0) for row in telemetry.calls)
            for key in ("input_tokens", "output_tokens", "total_tokens")
        },
        "calls": telemetry.calls,
        "runner_exit_code": exit_code,
        "token_scope": "Usage returned by successful responses only; not a provider invoice.",
        "scoring": "Original runner verdicts/metrics unchanged; provider errors are separate metadata.",
    }
    with args.metadata_output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(metadata, ensure_ascii=True, indent=2) + "\n")
    print(
        json.dumps(
            {
                "suite": args.suite,
                "runner_exit_code": exit_code,
                "provider_calls": len(telemetry.calls),
                "provider_error_counts": metadata["provider_error_counts"],
            }
        )
    )
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
