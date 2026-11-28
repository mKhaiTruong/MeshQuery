"""Measure the real UC03 core pipeline against the local seeded PostgreSQLs.

The benchmark excludes HTTP, UI and human approval time. It never writes
credentials, prompts, SQL text or raw query results to its output.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from time import perf_counter

from langchain_core.callbacks import get_usage_metadata_callback

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.agents.planner import PlannerTicket  # noqa: E402
from src.config import get_settings  # noqa: E402
from src.services.db_connectors import ConnectorRegistry  # noqa: E402
from src.services.executor import execute_plan  # noqa: E402
from src.services.reconciliation import ReconciliationEngine  # noqa: E402
from src.services.report_generator import build_draft  # noqa: E402
from src.services.ticket_service import LlmPlanner  # noqa: E402

QUESTION = "Tháng 10/2026, campaign nào có Reported ROAS cao nhưng Reconciled ROAS thấp?"
VN_TZ = timezone(timedelta(hours=7))


def _ms(start: float) -> float:
    return round((perf_counter() - start) * 1000, 3)


async def run_case(index: int, connector: ConnectorRegistry) -> dict:
    started = perf_counter()
    with get_usage_metadata_callback() as usage:
        phase = perf_counter()
        built = await LlmPlanner().plan(PlannerTicket(question=QUESTION))
        planner_ms = _ms(phase)
        if built.plan is None or not built.bindings:
            raise RuntimeError(f"Planner did not produce an executable UC03 plan: {built.status}")

        phase = perf_counter()
        results = execute_plan(built.plan, built.bindings, connector)
        query_ms = _ms(phase)
        if any(result.status != "ok" for result in results):
            raise RuntimeError("A domain query failed")

        phase = perf_counter()
        evidence = ReconciliationEngine().reconcile(built.plan, results)
        reconcile_ms = _ms(phase)
        if evidence.checks.grain != "pass":
            raise RuntimeError("Reconciliation grain check failed")

        phase = perf_counter()
        draft = build_draft(built.plan, evidence)
        report_ms = _ms(phase)
        if draft.summary_text is None:
            raise RuntimeError("Report builder did not produce a summary")

    models = usage.usage_metadata
    input_tokens = sum(item.get("input_tokens", 0) for item in models.values())
    output_tokens = sum(item.get("output_tokens", 0) for item in models.values())
    if not models or input_tokens + output_tokens == 0:
        raise RuntimeError("Provider did not return token usage; cannot claim a real-token benchmark")
    return {
        "ticket": index,
        "status": "pass",
        "latency_ms": {
            "planner": planner_ms,
            "query": query_ms,
            "reconcile": reconcile_ms,
            "report": report_ms,
            "total": _ms(started),
        },
        "query_domains_ms": {result.domain.value: result.elapsed_ms for result in results},
        "tokens": {"input": input_tokens, "output": output_tokens, "total": input_tokens + output_tokens},
        "models": sorted(models),
        "rows": len(draft.evidence.rows),
        "flagged": sum(row.flagged is True for row in draft.evidence.rows),
    }


async def run(tickets: int) -> dict:
    settings = get_settings()
    if settings.planner_llm != "openai" or not settings.openai_api_key:
        raise RuntimeError("Benchmark requires PLANNER_LLM=openai and a configured OPENAI_API_KEY")
    cases = []
    with ConnectorRegistry(settings) as connector:
        for index in range(1, tickets + 1):
            case = await run_case(index, connector)
            cases.append(case)
            print(f"ticket {index}/{tickets}: {case['status']} total={case['latency_ms']['total']}ms tokens={case['tokens']['total']}")
    return {
        "environment": "local",
        "measured_at_utc_plus_7": datetime.now(VN_TZ).isoformat(timespec="seconds"),
        "scope": "real LLM Planner -> seeded PostgreSQL queries -> reconciliation -> deterministic report; excludes HTTP, UI and human Gate time",
        "workload": {"question": QUESTION, "repetitions": tickets},
        "cases": cases,
        "median_ms": {stage: median(case["latency_ms"][stage] for case in cases)
                      for stage in ("planner", "query", "reconcile", "report", "total")},
        "tokens_total": {part: sum(case["tokens"][part] for case in cases)
                         for part in ("input", "output", "total")},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tickets", type=int, default=10)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.tickets < 1:
        parser.error("--tickets must be positive")
    report = asyncio.run(run(args.tickets))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
