"""B04 expectations exercised against the Planner, builder and available integrations."""

import json
from itertools import groupby
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import yaml
from langchain_core.messages import AIMessage

from src.agents.plan_builder import QueryValidator, build_query_plan
from src.agents.planner import PlannerError, PlannerTicket, analyze_ticket
from src.agents.query_registry import Domain
from src.models.schemas import PlanDecision, TicketCreate
from src.services.db_connectors import ConnectorRegistry
from src.services.ticket_service import LlmPlanner, TicketConflictError, TicketService

ROOT = Path(__file__).resolve().parents[1]
CASES = yaml.safe_load((ROOT / "golden/b04_uc03_evaluation_cases.yaml").read_text(encoding="utf-8"))["cases"]
PERIOD_FIELDS = ("period_start", "period_end", "compare_start", "compare_end")
UC03_OUTPUT = {
    "status": "ready",
    "intent": "UC03",
    "domains": ["marketing", "sales"],
    "metrics": ["reported_roas", "reconciled_roas"],
}


def _cases_for(stage):
    return [pytest.param(case, id=case["id"]) for case in CASES if stage in case["stage"]]


def _mock_response(case_id):
    # Provider fixtures are independent of expected. B02 still resolves the
    # ticket's dates, checks the ratio, and changes status when needed.
    if case_id == "B04_06":
        return {"status": "unsupported"}
    if case_id == "B04_07":
        return {
            **UC03_OUTPUT,
            "intent": "compare_period",
            "metrics": ["reconciled_roas"],
            "filters": {"period_start": "2026-10-01", "compare_start": "2026-09-01"},
        }
    return {**UC03_OUTPUT, "filters": {"channels": ["facebook"]} if case_id == "B04_02" else {}}


def _provider(case):
    response = AIMessage(content=json.dumps(_mock_response(case["id"])))
    return Mock(ainvoke=AsyncMock(return_value=response))


async def _analyze(case):
    return (await analyze_ticket(PlannerTicket.model_validate(case["ticket"]), llm=_provider(case))).analysis


def _assert_matching(actual, expected):
    assert {field: actual[field] for field in actual.keys() & expected.keys()} == {
        field: expected[field] for field in actual.keys() & expected.keys()
    }


@pytest.mark.parametrize("case", _cases_for("planner_plan"))
async def test_planner_plan(case):
    expected = case["expected"]
    validator = Mock(spec=QueryValidator)
    validator.estimate_rows.return_value = 50
    try:
        analysis = await _analyze(case)
    except PlannerError as exc:
        if not expected.get("controlled_error_or_clarification") or str(exc) != "invalid_planner_output":
            raise
        assert expected["plan_created"] is False
        return

    result = build_query_plan(analysis, validator=validator, max_rows_scanned=100)
    _assert_matching(
        {
            "planner_status": analysis.status,
            "intent": analysis.intent,
            "suggestions_nonempty": bool(analysis.suggestions),
            "plan_created": result.plan is not None,
            "controlled_error_or_clarification": analysis.status == "needs_clarification" and result.error is not None,
        },
        expected,
    )
    if result.plan is None:
        assert expected.get("query_plan", None) is None
        assert analysis.status != "ready"
        assert result.bindings == {}
        assert not validator.mock_calls
        _assert_matching({"query_plan": None, "sql_generated": False}, expected)
        return

    assert "query_plan" not in expected
    plan = result.plan
    params = plan.params.model_dump(mode="json")
    _assert_matching(
        {
            "plan_status": plan.status,
            "domains": plan.domains,
            "query_count": len(plan.queries),
            "channels": params["channels"],
            "low_ratio": params["low_ratio"],
            **{field: params[field] for field in PERIOD_FIELDS},
        },
        expected,
    )
    kind = expected.get("all_query_kind", expected.get("query_kind"))
    if kind is not None:
        assert {query.kind for query in plan.queries} == {kind}
    if "operations" in expected:
        # The YAML lists operation categories; UC03 has one ratio per ROAS metric.
        assert [op for op, _ in groupby(operation.op for operation in plan.operations)] == expected["operations"]
        ratios = [operation.args["name"] for operation in plan.operations if operation.op == "ratio"]
        assert ratios == ["reported_roas", "reconciled_roas"]
    if "operations_includes" in expected:
        assert expected["operations_includes"] in [operation.op for operation in plan.operations]
    if expected.get("sales_query_unfiltered"):
        sales = [query for query in plan.queries if query.domain == Domain.SALES]
        marketing = [query for query in plan.queries if query.domain == Domain.MARKETING]
        assert len(sales) == len(marketing) == 1
        assert ":channels" not in sales[0].sql
        assert "channels" not in result.bindings[sales[0].query_id]
        assert result.bindings[marketing[0].query_id]["channels"] == expected["channels"]


@pytest.fixture(scope="module")
def postgres_connectors():
    pytest.importorskip("psycopg2")
    pytest.importorskip("sqlalchemy")
    from sqlalchemy.exc import OperationalError

    from src.services.db_connectors import ConnectorRegistry

    with ConnectorRegistry() as connectors:
        for domain in Domain:
            try:
                with connectors.engine(domain).connect():
                    pass
            except OperationalError:
                pytest.skip(f"PostgreSQL {domain} unavailable using the configured reader connection")
        yield connectors


@pytest.fixture(scope="module")
def golden_report(postgres_connectors):
    from scripts.run_golden_sql import run

    return run()


@pytest.mark.parametrize("case", _cases_for("golden_sql"))
def test_golden_sql(case, golden_report):
    assert golden_report["linear_attribution_issues"] == []
    actual = next(row for row in golden_report["cases"] if row["id"] == case["sql_golden_ref"])
    assert actual["passed"], actual
    _assert_matching(
        {
            "marketing_campaign_ids": [row["campaign_id"] for row in actual["actual_by_domain"]["marketing"]],
            "unmatched_sales_campaign_ids": [row["campaign_id"] for row in actual["unmatched_sales"]],
        },
        case["expected"],
    )


@pytest.mark.parametrize("case", _cases_for("business_logic"))
async def test_business_logic(case):
    from src.models.schemas import Operation
    from src.services.reconciliation import ReconciliationEngine
    from tests.test_services.test_reconciliation import results_for

    # Expected source aggregates are independent SQL/seed goldens, not engine output.
    analysis = await _analyze(CASES[0])
    validator = Mock(spec=QueryValidator)
    validator.estimate_rows.return_value = 50
    plan = build_query_plan(analysis, validator=validator, max_rows_scanned=1000).plan
    assert plan is not None
    if "sql_golden_ref" in case:
        goldens = yaml.safe_load((ROOT / "golden/uc03_cases.yaml").read_text(encoding="utf-8"))["cases"]
        golden = next(item for item in goldens if item["id"] == case["sql_golden_ref"])
        marketing, sales = (golden["expected_by_domain"][domain] for domain in ("marketing", "sales"))
        plan.params.channels = golden["params"]["channels"]
    else:
        fixture = case["fixture"]
        marketing = fixture.get("marketing", fixture.get("rows", []))
        sales = fixture.get("sales", fixture.get("rows", []))
    plan.params.low_ratio = case.get("params", {}).get("low_ratio", 0.7)
    if not any(operation.op == "flag_roas_gap" for operation in plan.operations):
        plan.operations.append(Operation(op="flag_roas_gap", args={}))
    evidence = ReconciliationEngine().reconcile(plan, results_for(plan, marketing, sales))
    assert evidence.checks.grain == "pass"
    threshold = evidence.thresholds["2026-10"]
    expected = case["expected"]
    assert threshold.reported_roas_median == expected["median_reported_roas"]
    if "campaigns_with_spend" in expected:
        assert threshold.campaigns_with_spend == expected["campaigns_with_spend"]
    if "flagged_campaign_ids" in expected:
        assert sorted(row.campaign_id for row in evidence.rows if row.flagged) == expected["flagged_campaign_ids"]
    if case["id"] == "B04_10":
        assert {row.campaign_id for row in evidence.rows} == {"zero", "paid"}
        zero = next(row for row in evidence.rows if row.campaign_id == "zero")
        assert zero.reported_roas is zero.reconciled_roas is None
        assert "organic" in str(evidence.domain_results)


@pytest.mark.parametrize("case", _cases_for("validation_integration"))
async def test_synthetic_cost_policy(case):
    analysis = await _analyze(CASES[0])
    fixture = case["fixture"]
    validator = Mock(spec=QueryValidator)
    validator.estimate_rows.side_effect = lambda domain, sql, params: fixture["explain_estimates"][domain]
    result = build_query_plan(analysis, validator=validator, max_rows_scanned=fixture["max_rows_scanned"])
    assert result.plan is not None
    assert result.plan.status == case["expected"]["plan_status"]
    assert {query.domain: query.est_cost.rows_scanned for query in result.plan.queries} == fixture["explain_estimates"]


@pytest.mark.parametrize("case", _cases_for("validation_integration"))
async def test_postgres_explain(case, postgres_connectors):
    postgres = pytest.importorskip("eval.postgres_plan_validator")
    analysis = await _analyze(CASES[0])
    validator = postgres.PostgresQueryValidator(postgres_connectors)
    plan = build_query_plan(analysis, validator=validator, max_rows_scanned=case["fixture"]["max_rows_scanned"]).plan
    assert plan is not None
    assert len(plan.queries) == len(validator.ast_checks) == len(validator.explain_checks) == 2
    assert all(check["status"] == "passed" for check in validator.ast_checks)
    for query, check in zip(plan.queries, validator.explain_checks, strict=True):
        assert check["status"] == "passed"
        assert query.domain == check["domain"]
        assert query.est_cost.rows_scanned == check["rows_scanned"]
    # The YAML costs are synthetic. Derive a tight bound from the real plan
    # to exercise the same rejection policy without assuming a fixed DB estimate.
    largest_scan = max(query.est_cost.rows_scanned for query in plan.queries)
    assert largest_scan > 1, "Expected the seeded UC03 query to have a scan estimate above one row"
    blocked = build_query_plan(analysis, validator=validator, max_rows_scanned=largest_scan - 1)
    assert blocked.plan is not None
    assert blocked.plan.status == case["expected"]["plan_status"]


@pytest.mark.parametrize("case", _cases_for("validation_integration"))
async def test_gate1(case):
    fixture = case["fixture"]
    expected = case["expected"]
    uc03 = CASES[0]
    validator = Mock(spec=QueryValidator)
    validator.estimate_rows.side_effect = lambda domain, sql, params: fixture["explain_estimates"][domain]
    planner = LlmPlanner(_provider(uc03), validator=validator, max_rows_scanned=fixture["max_rows_scanned"])
    service = TicketService({}, planner)
    manager = SimpleNamespace(user_id="mgr_b04", role="manager", domains=frozenset())
    analyst = SimpleNamespace(user_id="ana_b04", role="analyst", domains=frozenset(Domain))
    connector = Mock(spec=ConnectorRegistry)
    connector.run_query.side_effect = AssertionError("A blocked plan must never reach the database")

    record = await service.create(TicketCreate.model_validate(uc03["ticket"]), manager)
    ticket_id = record.ticket.ticket_id
    plan = service.get_plan(ticket_id, analyst)
    assert plan.status == expected["plan_status"]
    assert (connector.run_query.call_count > 0) == expected["query_executed_before_approval"]
    assert expected["gate1_approvable"] is False

    with pytest.raises(TicketConflictError, match="Plan quét quá nhiều"):
        await service.decide_plan(ticket_id, PlanDecision(action="approve", revision=plan.revision), analyst, connector)

    connector.run_query.assert_not_called()
    record = service.get(ticket_id, analyst)
    assert record.ticket.status == "awaiting_plan_approval"
    assert record.draft_report is None
    from src.models.schemas import PlanDecision, TicketCreate
    from src.services.ticket_service import TicketConflictError, TicketService
    from tests.test_services.test_ticket_service import ANA, MGR, FakeConnector, FakePlanner

    analysis = await _analyze(CASES[0])
    validator = Mock(spec=QueryValidator)
    validator.estimate_rows.side_effect = lambda domain, sql, params: case["fixture"]["explain_estimates"][domain]
    built = build_query_plan(analysis, validator=validator, max_rows_scanned=case["fixture"]["max_rows_scanned"])
    service = TicketService({}, FakePlanner(built))
    connector = FakeConnector()
    record = await service.create(TicketCreate(question=CASES[0]["ticket"]["question"]), MGR)
    assert connector.calls == []
    with pytest.raises(TicketConflictError):
        await service.decide_plan(record.ticket.ticket_id, PlanDecision(action="approve", revision=1), ANA, connector)
    assert connector.calls == []
