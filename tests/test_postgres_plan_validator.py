"""Exercise the real PostgreSQL parser with a stubbed database transport."""

from datetime import date
from unittest.mock import MagicMock

import pytest

from src.agents.plan_builder import WriteNotAllowedError, build_query_plan
from src.agents.planner import AnalysisFilters, PlannerAnalysis
from src.agents.query_registry import Domain, PlannerIntent
from src.models.schemas import PlannerStatus

postgres = pytest.importorskip("eval.postgres_plan_validator")


def test_explain_uses_exact_plan_sql_and_bindings():
    connectors = MagicMock()
    connection = connectors.engine.return_value.connect.return_value.__enter__.return_value
    connection.execute.return_value.scalar_one.return_value = [
        {"Plan": {"Node Type": "Aggregate", "Plan Rows": 1, "Plans": [
            {"Node Type": "Seq Scan", "Relation Name": "test_relation", "Plan Rows": 43}
        ]}}
    ]
    validator = postgres.PostgresQueryValidator(connectors)
    analysis = PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=PlannerIntent.ROAS_GAP,
        domains=[Domain.MARKETING, Domain.SALES],
        metrics=["reported_roas", "reconciled_roas"],
        filters=AnalysisFilters(period_start=date(2026, 10, 1), period_end=date(2026, 11, 1), channels=["facebook"]),
    )
    result = build_query_plan(analysis, validator=validator, max_rows_scanned=100)
    assert result.plan is not None
    assert [call.args[0] for call in connectors.engine.call_args_list] == [Domain.MARKETING, Domain.SALES]
    assert len(connection.execute.call_args_list) == 2
    assert [call.args[0] for call in connection.exec_driver_sql.call_args_list] == [
        "SET TRANSACTION READ ONLY", "SET LOCAL search_path TO pg_catalog, public",
    ] * 2
    for query, call in zip(result.plan.queries, connection.execute.call_args_list, strict=True):
        statement, bindings = call.args
        assert str(statement) == "EXPLAIN (FORMAT JSON, ANALYZE FALSE) " + query.sql
        assert bindings == result.bindings[query.query_id]
        assert query.est_cost.rows_scanned == 43


@pytest.mark.parametrize("sql", [
    "SELECT * FROM ad_spend FOR UPDATE",
    "SELECT * FROM ad_spend; SELECT 1",
    "SELECT * INTO copy FROM ad_spend",
    "SELECT pg_sleep(1)",
    "WITH removed AS (DELETE FROM ad_spend RETURNING *) SELECT * FROM removed",
])
def test_ast_policy_rejects_unsafe_templates(sql):
    validator = postgres.PostgresQueryValidator(MagicMock())
    with pytest.raises(WriteNotAllowedError):
        validator.validate_sql(Domain.MARKETING, sql)
    validator.connectors.engine.assert_not_called()


def test_mismatched_bindings_stop_before_explain():
    validator = postgres.PostgresQueryValidator(MagicMock())
    sql = "SELECT * FROM ad_spend WHERE spend_date >= :period_start"
    validator.validate_sql(Domain.MARKETING, sql)
    with pytest.raises(postgres.PostgresValidationError, match="differ from the validated AST"):
        validator.estimate_rows(Domain.MARKETING, sql, {"period_end": date(2026, 11, 1)})
    validator.connectors.engine.assert_not_called()
