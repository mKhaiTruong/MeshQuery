"""Backend workflow coverage and independent fixture checks."""

import json
import logging
import os
from collections import Counter
from decimal import Decimal

import httpx
import pytest

from eval import run_backend_e2e as runner
from eval.backend_e2e_fixture import FixtureConnector, source_truth
from eval.backend_e2e_postgres import postgres_fixture
from src.agents import planner
from src.agents.query_registry import Domain
from src.services.auth import bearer_headers, user_from_token
from src.services.db_connectors import ConnectorError


def _caller(request) -> str:
    """user_id của request in-process: eval gửi Bearer token (shipping AUTH_MODE=jwt)."""
    return user_from_token(request.headers["authorization"].removeprefix("Bearer ")).user_id



@pytest.fixture(scope="module")
def cases():
    return runner.load_dataset()[0]


def test_frozen_case_counts_and_oracle(cases):
    assert len(cases) == len({case["id"] for case in cases}) == 30
    assert set(Counter(case["intent"] for case in cases).values()) == {5}
    assert all(case["final_status"] == "published" and case["rationale"] for case in cases)
    assert all(case["data"] and case["facts"] for case in cases)
    monthly = source_truth([{
        "query_id": "test", "domain": "marketing", "period": "2026-08",
        "bindings": {"period_start": "2026-08-01", "period_end": "2026-08-02", "channels": ["facebook"]},
    }])
    assert [(row["campaign_id"], row["ad_spend"]) for row in monthly["test"]["rows"]] == [
        ("fb_a", 4_000_000), ("fb_b", 5_000_000),
    ]


def test_source_oracle_respects_refund_boundary_and_linear_attribution():
    # Offset 7: 9M gross, 1M discount. Same-day and day-29 refunds
    # are included; day-30 is excluded. The campaign receives half the net.
    rows = source_truth([{
        "query_id": "test", "domain": "sales", "period": "2026-08",
        "bindings": {"period_start": "2026-08-08", "period_end": "2026-08-09", "as_of_date": "2026-12-05"},
    }])["test"]["rows"]
    assert next(row["reconciled_revenue"] for row in rows if row["campaign_id"] == "fb_a") == Decimal("3500000")


@pytest.mark.asyncio
async def test_real_routes_approvals_grounding_and_final_view(cases, monkeypatch):
    calls = []
    original = httpx.ASGITransport.handle_async_request

    def forbidden(*args, **kwargs):
        pytest.fail("Offline runner attempted to use the model provider")

    async def capture(transport, request):
        path = request.url.path
        body = await request.aread()
        calls.append((request.method, path, _caller(request)))
        if path.endswith("/plan/decision"):
            wrong = httpx.Request("POST", request.url, headers=bearer_headers(runner.MANAGER_ID), content=body)
            assert (await original(transport, wrong)).status_code == 403
        if path.endswith("/report/decision") and json.loads(body)["action"] == "approve":
            bad = {**json.loads(body), "edited_summary": "Doanh thu tăng chắc chắn 999999999 VND."}
            wrong = httpx.Request("POST", request.url, headers=bearer_headers(runner.ANALYST_ID), json=bad)
            assert (await original(transport, wrong)).status_code == 422
        return await original(transport, request)

    monkeypatch.setattr(planner, "get_llm", forbidden)
    monkeypatch.setattr(httpx.ASGITransport, "handle_async_request", capture)
    report = await runner.run_suite(cases[:1], "mock", 1, 10)
    row = report["cases"][0]
    assert row["verdict"] == "PASS"
    assert row["stages"]["reconciliation"]["verdict"] == "PASS"
    assert row["stages"]["insight"]["verdict"] == "PASS"
    assert [item[2] for item in calls] == ["mgr_01", *["ana_all"] * (len(calls) - 2), "mgr_01"]
    assert any(path.endswith("/report/insights/evidence") for _, path, _ in calls)
    assert calls[-1][1] == calls[1][1].removesuffix("/plan")


@pytest.mark.asyncio
@pytest.mark.parametrize("scenario", ["edit-remove", "regenerate"])
async def test_insight_lifecycle_through_ticket_api(cases, scenario):
    case = {**cases[0], "insight_lifecycle": scenario}
    report = await runner.run_suite([case], "mock", 1, 15)
    row = report["cases"][0]
    assert row["verdict"] == "PASS", row["stages"]["insight"]
    insight = row["stages"]["insight"]["actual"]
    assert [event["http"] for event in insight["reviews"]][2:4] == [409, 422]
    published = row["stages"]["final"]["actual"]["published_report"]["business_insights"]
    assert len(published) == (1 if scenario == "edit-remove" else 2)
    assert all(" | " in item["text"] for item in published)
    if scenario == "regenerate":
        assert {item["insight_id"] for item in published}.isdisjoint(
            item["insight_id"] for item in insight["generated"]["insights"]
        )
    else:
        assert published[0]["insight_id"] == insight["generated"]["insights"][0]["insight_id"]


@pytest.mark.asyncio
@pytest.mark.parametrize("intent", ["query_metric", "compare_period", "rank_metric", "filter_metric", "trend_analysis", "UC03"])
async def test_every_frozen_case_passes(cases, intent):
    """The grader once fell behind the report contract unnoticed (25 of 30 failed, every number right): CI runs all of it."""
    report = await runner.run_suite([case for case in cases if case["intent"] == intent], "mock", 1, 10)
    failed = {row["id"]: [name for name, stage in row["stages"].items() if stage["verdict"] in {"FAIL", "ERROR"}]
              for row in report["cases"] if row["verdict"] != "PASS"}
    assert not failed
    assert len(report["cases"]) == 5


@pytest.mark.parametrize(("case_id", "right", "wrong"), [
    ("E2E05", "Fixture TikTok: 277.000.000", "Fixture TikTok: 277.000.001"),  # one campaign, one period
    ("E2E05", "Tổng: 277.000.000 → 270.000.000", "Tổng: 270.000.000 → 277.000.000"),  # the two periods swapped
    ("E2E05", "2026-08 → 2026-09", "2026-08 → 2026-10"),  # heading names another month
    ("E2E04", "Fixture Google: 0.75", "Fixture Google: 0.76"),
    ("E2E04", "Fixture Email: không chi tiền → không chi tiền", "Fixture Email: 0.00 → không chi tiền"),
    ("E2E04", "\n- Fixture TikTok: 0.00 → 0.00 lần", ""),  # a campaign left out
])
def test_comparison_text_is_graded_number_by_number(cases, case_id, right, wrong):
    text = {
        "E2E05": "Chi phí quảng cáo các kỳ 2026-08 → 2026-09:\n- Tổng: 277.000.000 → 270.000.000 VND\n"
                 "- Fixture TikTok: 277.000.000 → 270.000.000 VND",
        "E2E04": "Reconciled ROAS các kỳ 2026-08 → 2026-11:\n- Tổng: 0.76 → 0.76 lần\n- Fixture Email: không chi tiền → không chi tiền\n"
                 "- Fixture Google: 0.75 → 0.75 lần\n- Fixture TikTok: 0.00 → 0.00 lần",
    }[case_id]
    case = next(case for case in cases if case["id"] == case_id)

    def accepted(summary):
        claims = runner.summary_claims(summary, case)
        return claims["complete"] and claims["hits"] == claims["total"] > 0

    assert accepted(text)
    assert text.count(right) == 1
    assert not accepted(text.replace(right, wrong))


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["sql", "number"])
async def test_downstream_stages_are_blocked(cases, failure):
    class ModifiedConnector(FixtureConnector):
        def run_query(self, domain, sql, *, params=None):
            result = super().run_query(domain, sql, params=params)
            if failure == "sql":
                self.executions[-1]["status"] = "source_error"
                raise ConnectorError("fixture outage")
            if domain == "marketing":
                result.rows[0]["ad_spend"] += 1
            return result

    report = await runner.run_suite(cases[:1], "mock", 1, 10, connector_factory=ModifiedConnector)
    row = report["cases"][0]
    expected_failure = "sql" if failure == "sql" else "data"
    assert row["stages"][expected_failure]["verdict"] == ("ERROR" if failure == "sql" else "FAIL")
    assert row["stages"]["gate2"]["verdict"] == "SKIPPED"
    assert report["summary"]["e2e_success_rate"]["total"] == 1
    assert report["summary"]["final_report_accuracy"]["total"] == 0


@pytest.mark.asyncio
async def test_few_shot_warning_does_not_overwrite_success(cases, monkeypatch):
    original = runner.run_runtime_case

    async def warn(*args, **kwargs):
        logging.getLogger("ai20k.planner").warning("planner_rag_retrieval_timeout after %.1fs", 1.5)
        return await original(*args, **kwargs)

    monkeypatch.setattr(runner, "run_runtime_case", warn)
    report = await runner.run_suite(cases[:1], "mock", 2, 10)
    assert report["summary"]["few_shot_rag_fallback_rate"]["hits"] == 2
    assert report["summary"]["e2e_success_rate"]["hits"] == 2
    assert report["summary"]["consistency_rate"]["hits"] == 1


@pytest.mark.skipif(os.getenv("DATA08_E2E_POSTGRES_TEST") != "1", reason="Opt in to isolated Docker fixture")
@pytest.mark.asyncio
async def test_native_postgres_executes_emitted_sql_in_both_domains(cases):
    with postgres_fixture() as connector_factory:
        connector = connector_factory()
        sql = runner.GOLDEN_SQL.read_text(encoding="utf-8")
        marketing, sales = sql.split("-- marketing\n", 1)[1].split("-- sales\n", 1)
        try:
            for domain, golden in ((Domain.MARKETING, marketing), (Domain.SALES, sales)):
                actual = connector.run_query(domain, golden).rows
                query = {"query_id": "golden", "domain": domain, "period": "2026-08",
                         "bindings": {"period_start": "2026-08-08", "period_end": "2026-08-09", "as_of_date": "2026-12-05"}}
                truth = source_truth([query])["golden"]["rows"]
                assert runner.compare([{key: row[key] for key in actual[0]} for row in truth], actual)
        finally:
            connector.close()
        report = await runner.run_suite(cases[:1], "mock", 1, 20, connector_factory=connector_factory)
    assert report["summary"]["e2e_success_rate"]["hits"] == 1
    assert {item["domain"] for item in report["cases"][0]["stages"]["sql"]["actual"]} == {"marketing", "sales"}
