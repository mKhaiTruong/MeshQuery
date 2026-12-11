"""Offline scoring for the independent GR07.3 catalog coverage fixture."""

import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from unittest.mock import Mock

from src.agents.capability_parameters import RankingParameters, ThresholdParameters
from src.agents.plan_builder import QueryValidator, build_query_plan
from src.agents.planner import AnalysisFilters, PlannerAnalysis
from src.agents.query_registry import METRIC_REGISTRY, Domain, PlannerIntent
from src.models.schemas import DomainResult, PlannerStatus, QueryPlanStatus
from src.services.reconciled_report_builder import ReconciledReportBuilder
from src.services.reconciliation import MKT_COLUMNS, SALES_COLUMNS, ReconciliationEngine
from src.services.report_builder_adapter import ReportBuilderAdapter
from src.services.verified_claim_catalog import build_verified_claim_catalog

FIXTURE = Path(__file__).with_name("datasets") / "gr07_catalog_coverage_v1.json"


def cases():
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


def replay(case):
    intent, metric = case["intent"], case["metric"]
    metrics = ["reported_roas", "reconciled_roas"] if intent == "UC03" else [metric]
    months = [date(2024, month, 1) for month in range(4, 8)]
    filters = {"grain": "month", "period_start": months[2], "period_end": months[3]}
    options, params = case.get("options", {}), {}
    if intent == "query_metric":
        params["metric_scope"] = "campaign"
    elif intent == "compare_period":
        filters.update(compare_start=months[1], compare_end=months[2])
    elif intent == "rank_metric":
        params["ranking"] = RankingParameters(**options)
    elif intent == "filter_metric":
        params["threshold"] = ThresholdParameters(**options)
    elif intent == "trend_analysis":
        filters["period_start"] = months[0]
        params["trend_periods"] = list(zip(months[:-1], months[1:], strict=True))
    elif "low_ratio" in options:
        filters["low_ratio"] = options["low_ratio"]
    domains = sorted(set().union(*(METRIC_REGISTRY[name].domains for name in metrics)))
    guard = Mock(spec=QueryValidator)
    guard.estimate_rows.return_value = 5
    result = build_query_plan(PlannerAnalysis(
        intent=PlannerIntent(intent), status=PlannerStatus.READY, metrics=metrics, domains=domains,
        filters=AnalysisFilters(**filters), **params,
    ), validator=guard, max_rows_scanned=100)
    plan = result.plan.model_copy(update={"status": QueryPlanStatus.APPROVED})
    raw = []
    for query in plan.queries:
        month = query.period[-2:]
        if query.domain == Domain.MARKETING:
            cols = MKT_COLUMNS
            rows = [
                [query.period, name, name, "facebook", cost * 1000, revenue * 1000]
                for name, cost, revenue in case["marketing"][month]
            ]
        else:
            cols = SALES_COLUMNS
            rows = [[query.period, name, revenue * 1000] for name, revenue in case["sales"][month]]
        raw.append(DomainResult(query_id=query.query_id, domain=query.domain, status="ok",
                                columns=list(cols), rows=rows, elapsed_ms=0))
    builder = ReportBuilderAdapter(ReconciliationEngine().reconcile, fallback=ReconciledReportBuilder())
    return plan, builder.build(plan, raw)


def _matches(claim, check):
    return (
        claim.operation == check["op"] and [o.subject for o in claim.operands] == check["subjects"]
        and ("relation" not in check or claim.relation == check["relation"])
        and ("metric" not in check or claim.result_metric == check["metric"])
        and ("kind" not in check or claim.operands[0].kind == check["kind"])
        and ("periods" not in check or [o.periods[0] for o in claim.operands] == check["periods"])
        and ("state" not in check or claim.expected is not None and claim.expected.state == check["state"])
        and ("value" not in check or claim.expected is not None and claim.expected.value == Decimal(check["value"]))
        and ("decision" not in check or claim.expected_decision is check["decision"])
    )


def measure(builder=build_verified_claim_catalog, *, repeats=1):
    reports = []
    for case in cases():
        plan, draft = replay(case)
        times = []
        for _ in range(repeats):
            start = perf_counter()
            catalog = builder(plan, draft.evidence)
            times.append((perf_counter() - start) * 1000)
        checks = [
            {"expected": check, "claim_ids": [c.claim_id for c in catalog.claims if _matches(c, check)]}
            for check in case["checks"]
        ]
        covered = sum(bool(check["claim_ids"]) for check in checks)
        reports.append(dict(case=case["id"], intent=case["intent"],
                            coverage="full" if covered == len(checks) else "partial" if covered else "missing",
                            checks=checks, size=len(catalog.claims), milliseconds=times))
    return reports
