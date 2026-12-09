"""Record one approved, non-sensitive live Planner fixture as JSONL."""

import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter

from eval.planner_runtime import run_runtime_case, runtime_snapshot
from src.agents.planner import PlannerError
from src.models.schemas import TicketCreate


async def run_case(uc_id: str, ticket: TicketCreate) -> dict:
    configuration = runtime_snapshot()
    record = {
        "uc_id": uc_id,
        "question": ticket.question,
        "period_hint": ticket.period_hint,
        "provider": configuration["planner_llm"],
        "model": configuration["model"],
        "configuration_snapshot": configuration,
        "intent": None,
        "domains": [],
        "metrics": [],
        "filters": None,
        "suggestions": [],
        "status": None,
        "llm_attempts": 0,
        "validation": "not_run",
        "validation_errors": [],
        "error": None,
    }
    start = perf_counter()
    trace = await run_runtime_case(ticket.model_dump(mode="json"))
    run = trace.pop("planner_run")
    trace.pop("builder_result")
    trace.pop("proposal_builder_result")  # #120: object Python, không ghi vào report JSON
    trace.pop("proposal_errors")
    errors = trace.pop("errors")
    record["runtime"] = trace
    if errors and isinstance(exc := errors[0], PlannerError):
        record.update(
            error=str(exc),
            llm_attempts=exc.attempts,
            validation="failed" if str(exc) == "invalid_planner_output" else "not_completed",
            validation_errors=list(exc.validation_errors),
        )
    elif run is not None:
        record.update(run.analysis.model_dump(mode="json"))
        record.update(
            llm_attempts=run.attempts,
            validation="passed",
            validation_errors=list(run.validation_errors),
        )
    if errors and record["error"] is None:
        record["error"] = type(errors[0]).__name__
    elif trace["http_status"] >= 400 and record["error"] is None:
        record["error"] = f"HTTP:{trace['http_status']}"
    record["elapsed_ms"] = round((perf_counter() - start) * 1000)
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uc-id", required=True)
    parser.add_argument("--question", required=True)
    parser.add_argument("--period-hint")
    parser.add_argument("--grain", choices=("week", "month"))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    fields = {"grain": args.grain} if args.grain is not None else {}
    ticket = TicketCreate(question=args.question, period_hint=args.period_hint, **fields)
    record = asyncio.run(run_case(args.uc_id, ticket))
    line = json.dumps(record, ensure_ascii=False)
    with args.output.open("a", encoding="utf-8") as output:
        output.write(line + "\n")
    print(line)
    return int(record["error"] is not None)


if __name__ == "__main__":
    raise SystemExit(main())
