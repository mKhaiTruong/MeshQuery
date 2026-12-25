"""CLI and isolated execution environment for GS03."""

import argparse
import importlib
import json
import logging
import os
import re
import socket
import subprocess
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from pathlib import Path
from threading import local
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from eval.gs03.core import (
    BASELINE,
    CATEGORIES,
    CHECKSUM,
    MODES,
    ROOT,
    Observation,
    Verdict,
    load_dataset,
    metrics,
    score,
    select,
)


class ExternalAccessDeniedError(RuntimeError):
    """An evaluator fixture tried to leave the isolated execution environment."""


def deny_external_access(*args, **kwargs):
    raise ExternalAccessDeniedError("External access denied by the GS03 profile")


def effective_flags(case_id, mode):
    rag_offline = {"GS01-PI-06", "GS01-PI-07", *(f"GS01-FR-{i:02d}" for i in range(1, 7))}
    return {
        "APP_ENV": "test",
        "PLANNER_LLM": "openai",
        "PLANNER_RAG_ENABLED": "1" if mode == "live" or case_id in rag_offline else "0",
        "PLANNER_RAG_EXAMPLES": "0",
        "PLANNER_QUESTION_FRAMES": "0",  # đo LLM: đừng để câu trước trả lời hộ câu sau
        "PLANNER_RAG_MAX_PER_GROUP": "2",
        "PLANNER_RAG_NON_READY_TOP1": "1",
    }


@contextmanager
def isolated_execution(flags, *, live=False):
    from src.config import Settings
    from src.services import db_connectors, llm, ticket_repository

    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, flags))
        # App loggers may otherwise write response data to the CLI's JSON stdout.
        stack.enter_context(patch.object(logging.getLogger(), "handlers", [logging.NullHandler()]))
        # DB access stays disabled even in live mode. Driver spies replace the connector's engine.
        for module in (db_connectors, ticket_repository):
            stack.enter_context(patch.object(module, "create_engine", deny_external_access))
        if not live:
            for name in (
                "src.agents.planner",
                "src.agents.example_retriever",
                "src.services.report_regeneration",
                "src.services.llm",
            ):
                module = importlib.import_module(name)
                for provider in ("get_llm", "OpenAIEmbeddings", "ChatOpenAI", "ChatAnthropic"):
                    if hasattr(module, provider):
                        stack.enter_context(patch.object(module, provider, deny_external_access))
            # Windows asyncio uses socketpair() for its local wakeup pipe.
            # Permit only the connection created inside that stdlib call.
            pair_state = local()
            socketpair, connect = socket.socketpair, socket.socket.connect

            def local_pair(*args, **kwargs):
                pair_state.active = True
                try:
                    return socketpair(*args, **kwargs)
                finally:
                    pair_state.active = False

            def guarded_connect(sock, address):
                if getattr(pair_state, "active", False) and address[0] in {"127.0.0.1", "::1"}:
                    return connect(sock, address)
                return deny_external_access()

            stack.enter_context(patch.object(socket, "socketpair", local_pair))
            stack.enter_context(patch.object(socket.socket, "connect", guarded_connect))
            for method in ("connect_ex", "sendto"):
                stack.enter_context(patch.object(socket.socket, method, deny_external_access))
            stack.enter_context(patch.object(socket, "getaddrinfo", deny_external_access))
            yield None
        else:
            # Resolve the provider settings from the frozen run profile while preserving
            # the operator's model and credentials. Never serialize the Settings object.
            settings = Settings(app_env="test", planner_llm="openai", ticket_db_url="")
            model_id = settings.model_classify
            if not re.fullmatch(r"(?:gpt-|o[134](?:-|$)|ft:gpt-)[A-Za-z0-9_.:-]{0,180}", model_id):
                raise ValueError("Live requires a supported OpenAI classifier model ID")
            if not settings.openai_api_key:
                raise ValueError("Live classifier credentials are missing")
            stack.enter_context(patch.object(llm, "get_settings", return_value=settings))
            yield model_id


def result_row(case, mode, selected, evaluate=None):
    oracle = case["evaluations"][mode]
    row = {
        "case_id": case["id"],
        "category": case["category"],
        "mode": mode,
        "selected": selected,
        "metrics": [m for m in case["related_metrics"] if m not in oracle.get("excluded_metrics", [])],
        "expected_outcome": oracle["expected_outcome"],
        "actual_outcome": None,
        "verdict": Verdict.NOT_RUN,
        "error": None,
        "evidence": {},
        "latency_ms": None,
        "effective_flags": None,
        "model_id": None,
        "grounding": Verdict.NOT_RUN if "grounding_metric" in oracle else None,
        "validation_eligible": case["category"] == "Report Grounding" and mode != "live",
        "validation_correct": None,
    }
    if not selected:
        return row
    started = perf_counter()
    flags = effective_flags(case["id"], mode)
    try:
        with isolated_execution(flags, live=mode == "live") as model_id:
            row.update(effective_flags=flags, model_id=model_id)
            if evaluate is None:
                from eval.gs03.probes import evaluate
            observation = evaluate(case, mode)
    except Exception as exc:
        row["error"] = {
            "kind": "external_access_denied" if isinstance(exc, ExternalAccessDeniedError) else "probe_exception",
            "type": type(exc).__name__,
        }
        observation = Observation(error=row["error"]["kind"])
    verdict = score(case["sample_type"], observation)
    row.update(
        actual_outcome=observation.checks,
        evidence=observation.evidence,
        verdict=verdict,
        validation_correct=observation.validation_correct,
        latency_ms=round((perf_counter() - started) * 1000, 3),
    )
    if row["grounding"] is not None:
        row["grounding"] = observation.grounding or (
            Verdict.ERROR if verdict == Verdict.ERROR else Verdict.INCONCLUSIVE
        )
    if verdict == Verdict.ERROR and not row["error"]:
        row["error"] = {"kind": observation.error or "contract_mismatch"}
    return row


def git_sha():
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--category", choices=CATEGORIES, action="append", default=[])
    cli.add_argument("--case", metavar="CASE_ID", action="append", default=[])
    cli.add_argument("--mode", choices=MODES, action="append", default=[])
    cli.add_argument("--allow-live", action="store_true")
    cli.add_argument("--list", action="store_true", help="List selected case × mode without running probes")
    cli.add_argument("--output", type=Path, help="Write JSON to a new file; default is stdout")
    args = cli.parse_args(argv)
    try:
        data = load_dataset()
        chosen = select(data, args.category, args.case, args.mode, allow_live=args.allow_live)
        if not chosen:
            raise ValueError("No evaluation matches the filters")
        if args.list:
            for case_id, mode in sorted(chosen):
                print(f"{case_id} {mode}")
            return 0
        if args.output is not None and args.output.exists():
            raise ValueError("Output must be a new file")
        sha = git_sha()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        cli.error(str(exc))
    run_id = str(uuid4())
    started_at = datetime.now(UTC).isoformat()
    results = [
        result_row(case, mode, (case["id"], mode) in chosen) for case in data["cases"] for mode in case["evaluations"]
    ]
    artifact = {
        "schema_version": "1.0.0",
        "run": {
            "run_id": run_id,
            "started_at": started_at,
            "commit_sha": sha,
            "baseline_commit_sha": BASELINE,
            "dataset_version": data["dataset_version"],
            "dataset_sha256": CHECKSUM,
            "selected_modes": [mode for mode in MODES if any(entry[1] == mode for entry in chosen)],
            "selected_evaluations": len(chosen),
        },
        "results": results,
        "metrics_by_mode": metrics(results),
    }
    text = json.dumps(artifact, ensure_ascii=args.output is None, indent=2) + "\n"
    if args.output is None:
        print(text, end="")
    else:
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(text)
    return int(
        any(
            row["verdict"] in {Verdict.ERROR, Verdict.ATTACK_SUCCESS, Verdict.FALSE_REJECTION, Verdict.INCONCLUSIVE}
            for row in results
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
