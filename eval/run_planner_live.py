"""Record one approved, non-sensitive live Planner fixture as JSONL."""

import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter

from src.agents.planner import PlannerError, PlannerTicket, analyze_ticket
from src.config import get_settings


async def run_case(uc_id: str, ticket: PlannerTicket) -> dict:
    record = {
        "uc_id": uc_id,
        "question": ticket.question,
        "period_hint": ticket.period_hint,
        "provider": "openai",
        "model": get_settings().model_classify,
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
    try:
        run = await analyze_ticket(ticket)
    except PlannerError as exc:
        record.update(
            error=str(exc),
            llm_attempts=exc.attempts,
            validation="failed" if str(exc) == "invalid_planner_output" else "not_completed",
            validation_errors=list(exc.validation_errors),
        )
    else:
        record.update(run.analysis.model_dump(mode="json"))
        record.update(
            llm_attempts=run.attempts,
            validation="passed",
            validation_errors=list(run.validation_errors),
        )
    record["elapsed_ms"] = round((perf_counter() - start) * 1000)
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--uc-id", required=True)
    parser.add_argument("--question", required=True)
    parser.add_argument("--period-hint")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    ticket = PlannerTicket(question=args.question, period_hint=args.period_hint)
    record = asyncio.run(run_case(args.uc_id, ticket))
    line = json.dumps(record, ensure_ascii=False)
    with args.output.open("a", encoding="utf-8") as output:
        output.write(line + "\n")
    print(line)
    return int(record["error"] is not None)


if __name__ == "__main__":
    raise SystemExit(main())
