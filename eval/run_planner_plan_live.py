"""Run B02 with OpenAI and B03 with fake or PostgreSQL validation."""

import argparse
import asyncio
import json
import sys
from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import asdict
from datetime import date
from pathlib import Path

from langsmith import tracing_context
from pydantic import ValidationError

# Support both python -m eval.run_planner_plan_live and direct script execution.
if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.agents.agentic_rag.planner_context import KnowledgeRetriever, RetrievalScope  # noqa: E402
from src.agents.plan_builder import PlanBuildError, QueryValidator, build_query_plan  # noqa: E402
from src.agents.planner import PlannerError, PlannerTicket, analyze_ticket  # noqa: E402
from src.agents.query_registry import Domain  # noqa: E402
from src.agents.template_selector import BindValue, TemplateError  # noqa: E402
from src.models.schemas import PlannerStatus  # noqa: E402

FAKE_ROWS_SCANNED = 0
DEFAULT_MAX_ROWS_SCANNED = 100_000


class FakeQueryValidator(QueryValidator):
    """Accept SQL without AST validation and return a synthetic row estimate."""

    def validate_sql(self, domain: Domain, sql: str) -> None:
        pass

    def estimate_rows(self, domain: Domain, sql: str, params: Mapping[str, BindValue]) -> int:
        return FAKE_ROWS_SCANNED


async def run_case(
    ticket: PlannerTicket, *, validator_mode: str = "fake", max_rows_scanned: int = DEFAULT_MAX_ROWS_SCANNED,
    knowledge_scope: RetrievalScope | None = None, knowledge_retriever: KnowledgeRetriever | None = None,
) -> tuple[dict, int]:
    report = {
        "ticket": ticket.model_dump(mode="json"),
        "b02": {"mode": "openai_live"},
        "b03": {
            "status": "not_run",
            "validator": validator_mode,
            "postgresql_validation": "not_run",
        },
    }
    b02 = report["b02"]
    b03 = report["b03"]
    try:
        with tracing_context(enabled=False):
            run = await analyze_ticket(
                ticket, knowledge_scope=knowledge_scope, knowledge_retriever=knowledge_retriever,
                observe_retrieval=lambda trace: report.update(retrieval=asdict(trace)),
            )
    except PlannerError as exc:
        b02.update(
            validation="failed" if str(exc) == "invalid_planner_output" else "not_completed",
            attempts=exc.attempts,
            validation_errors=list(exc.validation_errors),
            error=str(exc),
        )
        return report, 1

    analysis = run.analysis
    b02.update(
        analysis=analysis.model_dump(mode="json"),
        validation="passed",
        attempts=run.attempts,
        validation_errors=list(run.validation_errors),
    )
    if analysis.status != PlannerStatus.READY:
        b03["reason"] = {
            PlannerStatus.NEEDS_CLARIFICATION: "The planner needs clarification. See b02.analysis.suggestions.",
            PlannerStatus.UNSUPPORTED: "The planner classified the request as unsupported.",
        }[analysis.status]
        return report, 0

    try:
        with ExitStack() as cleanup:
            validator: QueryValidator
            if validator_mode == "postgres":
                try:
                    from eval.postgres_plan_validator import PostgresQueryValidator, PostgresValidationError
                    from src.services.db_connectors import ConnectorRegistry
                except ImportError:
                    b03.update(
                        status="failed",
                        error="PostgreSQL validation requires pglast, sqlalchemy and psycopg2-binary.",
                    )
                    return report, 1
                postgres = PostgresQueryValidator(cleanup.enter_context(ConnectorRegistry()))
                validator = postgres
                b03["postgresql_validation"] = "started"
                b03["validation"] = {
                    "sql_ast": postgres.ast_checks,
                    "explain": postgres.explain_checks,
                    "rows_scanned_source": "sum_of_plan_rows_for_relation_scans",
                }
            else:
                validator = FakeQueryValidator()
                b03["validation"] = {
                    "sql_ast": "skipped_by_fake",
                    "explain": "skipped_by_fake",
                    "rows_scanned_source": "synthetic",
                }
            result = build_query_plan(analysis, validator=validator, max_rows_scanned=max_rows_scanned)
    except (PlanBuildError, TemplateError, ValidationError) as exc:
        b03.update(status="failed", error=str(exc))
        if b03["postgresql_validation"] == "started":
            b03["postgresql_validation"] = "failed"
            cause = exc.__cause__
            if isinstance(cause, ImportError):
                b03["detail"] = "PostgreSQL driver unavailable. Install psycopg2-binary."
            elif isinstance(cause, PostgresValidationError):
                b03["detail"] = str(cause)
        return report, 1

    if validator_mode == "postgres":
        b03["postgresql_validation"] = "passed" if result.plan is not None else (
            "failed" if postgres.ast_checks else "not_run"
        )
        if result.plan is not None:
            for check, query in zip(postgres.explain_checks, result.plan.queries, strict=True):
                check["query_id"] = query.query_id
    b03.update(
        status=result.status,
        max_rows_scanned=max_rows_scanned,
        query_plan=result.plan.model_dump(mode="json") if result.plan is not None else None,
        bindings={
            query_id: {name: value.isoformat() if isinstance(value, date) else value for name, value in params.items()}
            for query_id, params in result.bindings.items()
        },
        error=result.error.model_dump(mode="json", exclude_none=True) if result.error is not None else None,
    )
    return report, int(result.status != PlannerStatus.READY)


class FailingEvalRetriever:
    async def retrieve(self, question: str, scope: RetrievalScope) -> tuple:
        raise RuntimeError("synthetic retrieval failure")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--question", required=True)
    parser.add_argument("--period-hint")
    parser.add_argument("--validator", choices=["fake", "postgres"], default="fake")
    parser.add_argument("--max-rows-scanned", type=int, default=DEFAULT_MAX_ROWS_SCANNED)
    parser.add_argument("--output", type=Path, help="Also write the JSON trace to this file.")
    parser.add_argument("--knowledge-role", choices=("manager", "analyst"), help="Synthetic evaluation scope.")
    parser.add_argument("--knowledge-domain", choices=tuple(Domain), action="append", default=[])
    parser.add_argument("--simulate-retrieval-error", action="store_true", help="Inject a failure into the evaluation backend.")
    args = parser.parse_args()
    if args.max_rows_scanned <= 0:
        parser.error("--max-rows-scanned must be positive")
    try:
        ticket = PlannerTicket(question=args.question, period_hint=args.period_hint)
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
