"""Câu góp ý mẫu phải làm plan khác đi (Khuê 2026-12-25: ✗ "September 2026" mà chip ghi "Đổi kỳ sang tháng 9/2026")."""

import json
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import pytest

from src.agents.capability_parameters import ThresholdParameters
from src.agents.plan_builder import QueryValidator
from src.agents.query_registry import PlannerIntent
from src.models.schemas import QueryPlan
from src.services.revise_examples import revise_examples
from tests.test_agents.plan_revision.support import initial_plan, metric_plan, revise

CASES = json.loads((Path(__file__).parents[1] / "fixtures" / "revise-examples.json").read_text(encoding="utf-8"))


@pytest.fixture
def guard():
    validator = Mock(spec_set=QueryValidator)
    validator.estimate_rows.return_value = 10
    return validator


def _plan(case) -> QueryPlan:
    query = {
        "domain": "marketing", "source": "postgres", "template_id": "t", "template_version": 1, "kind": "template", "sql": "SELECT 1",
        "diff_from_template": None, "variant_reason": None, "est_cost": {"rows_scanned": 10},
    }
    compare = {"compare_start": "2026-09-01", "compare_end": "2026-10-01"} if case["op"]["op"] == "compare_period" else {}
    return QueryPlan.model_validate({
        "status": "awaiting_approval", "revision": 1, "domains": ["marketing"], "metrics": ["ad_spend"], "operations": [case["op"]], "summary": "",
        "params": {"grain": "month", "period_start": "2026-10-01", "period_end": "2026-11-01", "attribution": "linear", "currency": "VND", **compare, **case["params"]},
        "queries": [{**query, "query_id": f"q_{period}", "period": period} for period in case["periods"]],
    })


@pytest.mark.parametrize("case", CASES, ids=[case["name"] for case in CASES])
def test_shared_cases_with_the_web(case):
    assert revise_examples(_plan(case)) == case["expected"]


@pytest.mark.parametrize("build", [
    initial_plan,
    lambda guard: metric_plan(guard, PlannerIntent.RANK_METRIC),
    lambda guard: metric_plan(guard, PlannerIntent.FILTER_METRIC, threshold=ThresholdParameters(operator="gte", value=Decimal(300_000_000), unit="VND")),
], ids=["uc03", "rank", "filter"])
async def test_every_example_code_can_read_changes_the_plan(guard, build):
    plan = build(guard)
    read_by_code = [x for x in revise_examples(plan) if not x.startswith(("Chỉ lấy", "Không loại"))]  # 2 loại này cần AI
    assert len(read_by_code) >= 3
    for example in read_by_code:
        llm = Mock(ainvoke=AsyncMock())
        built = await revise(guard, plan, example, llm)
        llm.ainvoke.assert_not_awaited()
        assert built.plan is not None, (example, built.error)
        assert (built.plan.params, built.plan.operations) != (plan.params, plan.operations), example
