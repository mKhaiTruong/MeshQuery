"""Run the ticket Planner with runtime validation or an explicit validator override."""

import argparse
import asyncio
import json
import sys
from collections.abc import Mapping
from contextlib import ExitStack
from datetime import date
from pathlib import Path

from pydantic import ValidationError

# Support both python -m eval.run_planner_plan_live and direct script execution.
if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.agents.agentic_rag.planner_context import KnowledgeRetriever, RetrievalScope  # noqa: E402
from eval.planner_runtime import run_runtime_case, runtime_snapshot  # noqa: E402
from src.agents.plan_builder import QueryValidator  # noqa: E402
from src.agents.planner import PlannerError  # noqa: E402
from src.agents.query_registry import Domain  # noqa: E402
from src.agents.template_selector import BindValue  # noqa: E402
from src.models.schemas import PlannerStatus, TicketCreate  # noqa: E402

FAKE_ROWS_SCANNED = 0


class FakeQueryValidator(QueryValidator):
    """Accept SQL without AST validation and return a synthetic row estimate."""

    def validate_sql(self, domain: Domain, sql: str) -> None:
        pass

    def estimate_rows(self, domain: Domain, sql: str, params: Mapping[str, BindValue]) -> int:
        return FAKE_ROWS_SCANNED


async def run_case(
    ticket: TicketCreate, *, validator_mode: str = "runtime", max_rows_scanned: int | None = None,
    knowledge_scope: RetrievalScope | None = None, knowledge_retriever: KnowledgeRetriever | None = None,
) -> tuple[dict, int]:
    snapshot = runtime_snapshot()
    report = {
        "ticket": ticket.model_dump(mode="json"),
        "configuration_snapshot": snapshot,
        "b02": {"mode": snapshot["planner_llm"]},
        "b03": {"status": "not_run", "validator": validator_mode, "postgresql_validation": "not_run"},
    }
    b02, b03 = report["b02"], report["b03"]
    with ExitStack() as cleanup:
        validator = None
        if validator_mode == "fake":
            validator = FakeQueryValidator()
        elif validator_mode == "postgres":
            try:
                from eval.postgres_plan_validator import PostgresQueryValidator
                from src.services.db_connectors import ConnectorRegistry
            except ImportError:
                b03.update(status="failed", error="PostgreSQL validation dependencies unavailable.")
                return report, 1
            validator = PostgresQueryValidator(cleanup.enter_context(ConnectorRegistry()))
            b03["validation"] = {
                "sql_ast": validator.ast_checks, "explain": validator.explain_checks,
                "rows_scanned_source": "sum_of_plan_rows_for_relation_scans",
            }
        trace = await run_runtime_case(
            ticket.model_dump(mode="json"), knowledge_scope=knowledge_scope,
            knowledge_retriever=knowledge_retriever, validator=validator, max_rows_scanned=max_rows_scanned,
        )
    run, result, errors = (trace.pop(key) for key in ("planner_run", "builder_result", "errors"))
    trace.pop("proposal_builder_result")  # #120: build ứng viên đề xuất, không phải plan của ticket
    trace.pop("proposal_errors")
    report["runtime"] = trace
    report["retrieval"] = trace["retrieval"]
    if run is not None:
        b02.update(analysis=run.analysis.model_dump(mode="json"), validation="passed",
                   attempts=run.attempts, validation_errors=list(run.validation_errors))
    if errors:
        exc = errors[0]
        if isinstance(exc, PlannerError):
            b02.update(validation="failed" if str(exc) == "invalid_planner_output" else "not_completed",
                       attempts=exc.attempts, validation_errors=list(exc.validation_errors), error=str(exc))
        else:
            b03.update(status="failed", error=str(exc))
        if validator_mode == "postgres" and validator.ast_checks:
            b03["postgresql_validation"] = "failed"
        return report, 1
    if result is None:
        b03["error"] = f"HTTP:{trace['http_status']}"
        return report, 1
    if validator_mode == "postgres" and validator.ast_checks:
        b03["postgresql_validation"] = "passed" if result.plan is not None else "failed"
        if result.plan is not None:
            for check, query in zip(validator.explain_checks, result.plan.queries, strict=True):
                check["query_id"] = query.query_id
    b03.update(
        status=result.status,
        max_rows_scanned=trace["max_rows_scanned"],
        query_plan=result.plan.model_dump(mode="json") if result.plan is not None else None,
        bindings={
            query_id: {name: value.isoformat() if isinstance(value, date) else value for name, value in params.items()}
            for query_id, params in result.bindings.items()
        },
        error=result.error.model_dump(mode="json", exclude_none=True) if result.error is not None else None,
    )
    if run is not None and run.analysis.status != PlannerStatus.READY:
        return report, 0
    return report, int(result.status != PlannerStatus.READY or result.plan is None)


class FailingEvalRetriever:
    async def retrieve(self, question: str, scope: RetrievalScope) -> tuple:
        raise RuntimeError("synthetic retrieval failure")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--question", required=True)
    parser.add_argument("--period-hint")
    parser.add_argument("--grain", choices=("week", "month"))
    parser.add_argument("--validator", choices=["runtime", "fake", "postgres"], default="runtime")
    parser.add_argument("--max-rows-scanned", type=int)
    parser.add_argument("--output", type=Path, help="Also write the JSON trace to this file.")
    parser.add_argument("--knowledge-role", choices=("manager", "analyst"), help="Synthetic evaluation scope.")
    parser.add_argument("--knowledge-domain", choices=tuple(Domain), action="append", default=[])
    parser.add_argument("--simulate-retrieval-error", action="store_true", help="Inject a failure into the evaluation backend.")
    args = parser.parse_args()
    if args.max_rows_scanned is not None and args.max_rows_scanned <= 0:
        parser.error("--max-rows-scanned must be positive")
    try:
        fields = {"grain": args.grain} if args.grain is not None else {}
        ticket = TicketCreate(question=args.question, period_hint=args.period_hint, **fields)
    except ValidationError as exc:
        parser.error(str(exc))
    if (args.knowledge_domain or args.simulate_retrieval_error) and not args.knowledge_role:
        parser.error("Knowledge domains and failure simulation require --knowledge-role")
    scope = (
        RetrievalScope(args.knowledge_role, frozenset(Domain(item) for item in args.knowledge_domain))
        if args.knowledge_role else None
    )
    report, exit_code = asyncio.run(run_case(
        ticket, validator_mode=args.validator, max_rows_scanned=args.max_rows_scanned, knowledge_scope=scope,
        knowledge_retriever=FailingEvalRetriever() if args.simulate_retrieval_error else None,
    ))
    # Keep stdout portable on Windows even when redirected to a legacy code page.
    output = json.dumps(report, indent=2) + "\n"
    if args.output is not None:
        try:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(output, encoding="utf-8")
        except OSError as exc:
            print(output, end="")
            parser.exit(1, f"Could not write JSON trace: {exc}\n")
    print(output, end="")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
