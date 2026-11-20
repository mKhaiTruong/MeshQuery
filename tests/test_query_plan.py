"""B01 contract tests without SQL execution or a model provider."""

import pytest
from pydantic import ValidationError

from src.agents.query_registry import DOMAIN_REGISTRY, INTENT_REGISTRY, METRIC_REGISTRY
from src.models.schemas import PlannerOutcome, QueryPlan


@pytest.fixture
def plan_data():
    return {
        "status": "awaiting_approval",
        "revision": 1,
        "domains": ["marketing", "sales"],
        "metrics": ["reconciled_roas"],
        "operations": [
            {
                "op": "ratio",
                "args": {
                    "name": "reconciled_roas",
                    "num": "reconciled_revenue",
                    "den": "ad_spend",
                },
            },
        ],
        "params": {
            "period_start": "2026-10-01",
            "period_end": "2026-11-01",
            "attribution": "linear",
            "currency": "VND",
        },
        "summary": "Reconciled ROAS by campaign",
        "queries": [
            {
                "query_id": domain,
                "domain": domain,
                "period": "2026-10",
                "source": "postgres",
                "template_id": domain,
                "template_version": 1,
                "kind": "template",
                "sql": "SELECT 1",
                "est_cost": {"rows_scanned": 0},
            }
            for domain in ("marketing", "sales")
        ],
    }


def test_ready_outcome_has_contract_plan(plan_data):
    result = PlannerOutcome(status="ready", plan=QueryPlan.model_validate(plan_data))
    payload = result.model_dump(mode="json")["plan"]
    assert payload["status"] == "awaiting_approval"
    assert payload["params"]["period_start"] == "2026-10-01"
    assert payload["params"]["grain"] == "month"
    assert payload.keys() == plan_data.keys()


def test_needs_clarification():
    outcome = PlannerOutcome(status="needs_clarification", suggestions=["Tháng 10/2026"])
    assert outcome.plan is None
    with pytest.raises(ValidationError, match="Suggestions are required"):
        PlannerOutcome(status="needs_clarification")


def test_unsupported(plan_data):
    assert PlannerOutcome(status="unsupported").plan is None
    with pytest.raises(ValidationError, match="Only ready outcomes"):
        PlannerOutcome(status="unsupported", plan=QueryPlan.model_validate(plan_data))


@pytest.mark.parametrize("revision", [0, -1, 1.5, True, "1"])
def test_invalid_revision(plan_data, revision):
    with pytest.raises(ValidationError) as exc:
        QueryPlan.model_validate(plan_data | {"revision": revision})
    assert exc.value.errors()[0]["loc"] == ("revision",)


def test_unknown_domain(plan_data):
    with pytest.raises(ValidationError) as exc:
        QueryPlan.model_validate(plan_data | {"domains": ["marketing", "finance"]})
    assert exc.value.errors()[0]["loc"] == ("domains", 1)


def test_unknown_metric(plan_data):
    with pytest.raises(ValidationError, match="Unknown metric: invented_metric"):
        QueryPlan.model_validate(plan_data | {"metrics": ["invented_metric"]})


def test_reconciled_roas_requires_sales(plan_data):
    plan_data["domains"] = ["marketing"]
    plan_data["queries"] = plan_data["queries"][:1]
    with pytest.raises(ValidationError, match=r"reconciled_roas requires domain\(s\): sales"):
        QueryPlan.model_validate(plan_data)


@pytest.mark.parametrize("status", ["ready", "needs_clarification", "unsupported", "unknown"])
def test_invalid_api_plan_status(plan_data, status):
    with pytest.raises(ValidationError) as exc:
        QueryPlan.model_validate(plan_data | {"status": status})
    assert exc.value.errors()[0]["loc"] == ("status",)


def test_compare_period_requires_a_query_per_domain_and_period(plan_data):
    plan_data["operations"].append({"op": "compare_period", "args": {}})
    with pytest.raises(ValidationError, match="Comparison dates"):
        QueryPlan.model_validate(plan_data)
    plan_data["params"].update(compare_start="2026-09-01", compare_end="2026-10-01")
    with pytest.raises(ValidationError, match="one query per domain and period"):
        QueryPlan.model_validate(plan_data)
    plan_data["queries"] += [
        query | {"period": "2026-09", "query_id": f"{query['query_id']}_base"} for query in plan_data["queries"]
    ]
    assert len(QueryPlan.model_validate(plan_data).queries) == 4


def test_flag_roas_gap_ratio(plan_data):
    plan_data["operations"].append({"op": "flag_roas_gap", "args": {}})
    assert QueryPlan.model_validate(plan_data).params.low_ratio == 0.7
    plan_data["params"]["low_ratio"] = 0
    with pytest.raises(ValidationError, match="low_ratio"):
        QueryPlan.model_validate(plan_data)


def test_variant_requires_metadata_and_matching_status(plan_data):
    query = plan_data["queries"][0]
    query["kind"] = "variant"
    with pytest.raises(ValidationError, match="Variants require"):
        QueryPlan.model_validate(plan_data)
    query.update(diff_from_template="example diff", variant_reason="example reason")
    with pytest.raises(ValidationError, match="awaiting_approval requires template"):
        QueryPlan.model_validate(plan_data)
    plan_data["status"] = "awaiting_variant_approval"
    assert QueryPlan.model_validate(plan_data).queries[0].kind == "variant"


def test_registry_contains_documented_catalog():
    assert DOMAIN_REGISTRY == {"marketing", "sales"}
    assert INTENT_REGISTRY == {"UC03", "compare_period"}
    assert set(METRIC_REGISTRY) == {
        "ad_spend",
        "attributed_revenue",
        "reconciled_revenue",
        "reported_roas",
        "reconciled_roas",
    }
    assert METRIC_REGISTRY["reported_roas"].inputs == ("attributed_revenue", "ad_spend")
    assert METRIC_REGISTRY["reconciled_roas"].domains == DOMAIN_REGISTRY
