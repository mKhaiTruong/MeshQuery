"""Evaluate DATA-08 through its Backend API against isolated test fixtures."""

import argparse
import asyncio
import hashlib
import json
import logging
import re
import traceback
from collections import Counter, defaultdict
from contextlib import contextmanager, nullcontext
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from time import perf_counter

import httpx
import yaml
from langchain_core.callbacks import get_usage_metadata_callback
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from eval.backend_e2e_fixture import (
    FIXTURE_VERSION,
    SCHEMA,
    FixtureConnector,
    fixture_rows,
    merged_periods,
    report_truth,
    source_truth,
    total_metric,
    values_by_period,
)
from eval.backend_e2e_insights import OPERATIONS, expects_insights, independent_facts, mock_insight_model, score_insight
from eval.backend_e2e_postgres import postgres_fixture
from eval.cost_latency import (
    attach_cost_report,
    cost_markdown,
    load_pricing,
    measure_case,
    measure_suite,
    repository_snapshot,
)
from eval.planner_runtime import MANAGER_ID, override_rag_flags, run_runtime_case, runtime_snapshot
from eval.run_ticket_semantics import latency, load_cases, plan_snapshot, rate
from src.agents.planner import PlannerError
from src.config import get_settings
from src.models.schemas import PlanDecision, QueryPlan, ReportDecision, TicketCreate, TicketView
from src.services.auth import bearer_headers

HERE = Path(__file__).resolve().parent
DATASET = HERE / "datasets/backend_e2e_v1.yaml"
CHECKSUM = DATASET.with_suffix(".sha256")
GOLDEN_SQL = HERE / "datasets/backend_e2e_golden.sql"
ANALYST_ID = "ana_all"
STAGES = ("create", "plan", "gate1", "sql", "data", "reconciliation", "report", "insight", "grounding", "gate2", "final")
LOGGER = logging.getLogger(__name__)
NUMERIC_COLUMNS = {"ad_spend", "attributed_revenue", "reconciled_revenue"}
METRIC_LABEL = {
    "ad_spend": "Chi phí quảng cáo", "attributed_revenue": "Doanh thu quy gán",
    "reconciled_revenue": "Doanh thu đối soát", "reported_roas": "Reported ROAS", "reconciled_roas": "Reconciled ROAS",
}


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def fixture_digest():
    payload = json.dumps([FIXTURE_VERSION, SCHEMA, fixture_rows()], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode()).hexdigest()


def shift_period(value, step, grain):
    """Shift a frozen label's dates to another comparable fixture window."""
    if isinstance(value, dict):
        return {key: val if key == "as_of_date" else shift_period(val, step, grain) for key, val in value.items()}
    if isinstance(value, list):
        return [shift_period(item, step, grain) for item in value]
    if not isinstance(value, str):
        return value
    if re.fullmatch(r"\d{4}-W\d\d", value):
        year, week = value.split("-W")
        shifted = date.fromisocalendar(int(year), int(week), 1) + timedelta(weeks=step)
        iso_year, iso_week, _ = shifted.isocalendar()
        return f"{iso_year}-W{iso_week:02}"
    if re.fullmatch(r"\d{4}-\d\d(-\d\d)?", value):
        day = date.fromisoformat(value if len(value) == 10 else value + "-01")
        if grain == "week":
            shifted = day + timedelta(weeks=step)
        else:
            year, month = divmod(day.year * 12 + day.month - 1 + step, 12)
            shifted = day.replace(year=year, month=month + 1)
        return shifted.isoformat()[:len(value)]
    return value


def load_dataset():
    spec = yaml.safe_load(DATASET.read_text(encoding="utf-8"))
    path = DATASET.parent / spec["source"]
    hashes = {"dataset": digest(DATASET), "source": digest(path), "fixture": fixture_digest(),
              "oracle": digest(HERE / "backend_e2e_fixture.py"), "golden_sql": digest(GOLDEN_SQL)}
    if hashes != json.loads(CHECKSUM.read_text(encoding="ascii")):
        raise ValueError("Dataset, AR11 source, fixture or oracle SHA-256 mismatch")
    if spec["version"] != 1 or spec["fixture"] != FIXTURE_VERSION:
        raise ValueError("Unsupported dataset or fixture version")
    sources = {case["id"]: case for case in load_cases(path)}
    cases = []
    for item in spec["cases"]:
        source = sources[item["source"]]
        ticket = dict(source["ticket"])
        analysis, plan = source["expected_analysis"], source["expected_plan"]
        if step := item.get("shift"):
            ticket["question"] = item["question"]
            grain = plan["params"]["grain"]
            analysis, plan = (shift_period(label, step, grain) for label in (analysis, plan))
        raw = source_truth(plan["queries"])
        case = {
            "id": item["id"], "source": item["source"], "ticket": TicketCreate.model_validate(ticket).model_dump(mode="json"),
            "intent": analysis["intent"], "analysis": analysis, "plan": plan, "data": raw, "facts": report_truth(plan, raw),
            "domain": plan["domains"],
            "lifecycle": ["awaiting_plan_approval", "awaiting_report_review", "published"],
            "grounding": "independent_facts_match",
            "final_status": "published",
            "coverage_tags": [analysis["intent"], plan["params"]["grain"], *plan["domains"]],
            "rationale": source.get("label_reason", "Áp dụng contract nghiệp vụ và fixture tổng hợp độc lập."),
        }
        case["insight_facts"] = independent_facts(case)
        cases.append(case)
    if len({case["id"] for case in cases}) != 30 or len(cases) != 30 or sorted(Counter(
        case["intent"] for case in cases
    ).values()) != [5] * 6:
        raise ValueError("Expected 30 unique cases across six intents")
    return cases, hashes


def mock_planner(case):
    analysis = case["analysis"]
    messages = [analysis]
    if case["intent"] == "query_metric":
        messages.append({"verdict": "match", "metric": analysis["metrics"][0], "quote": case["ticket"]["question"]})
    if case.get("report_regeneration"):
        messages.append({"status": "ready", "presentation": {
            "detail": "explain", "language": "technical", "layout": "bullets",
        }})
    pending = iter(messages)
    return RunnableLambda(lambda _: AIMessage(content=json.dumps(next(pending))))


def compare(expected, actual):
    if isinstance(expected, dict):
        return isinstance(actual, dict) and expected.keys() == actual.keys() and all(
            compare(value, actual[key]) for key, value in expected.items()
        )
    if isinstance(expected, list):
        return isinstance(actual, list) and len(expected) == len(actual) and all(
            compare(a, b) for a, b in zip(expected, actual, strict=True)
        )
    if type(expected) in {int, float, Decimal}:
        if actual is None or isinstance(actual, bool):
            return False
        try:
            observed, target = Decimal(str(actual)), Decimal(str(expected))
            return observed.is_finite() and abs(target - observed) <= Decimal("0.00000001")
        except ArithmeticError:
            return False
    return type(actual) is type(expected) and expected == actual


def accuracy_items(expected, actual):
    """Align raw rows by query, period and campaign. Count extra rows as errors."""
    totals = Counter()
    for key in expected.keys() | actual.keys():
        expected_rows = {(row["period"], row["campaign_id"]): row for row in expected.get(key, {}).get("rows", [])}
        actual_rows = {(row["period"], row["campaign_id"]): row for row in actual.get(key, {}).get("rows", [])}
        for row_key in expected_rows.keys() | actual_rows.keys():
            left, right = expected_rows.get(row_key), actual_rows.get(row_key)
            totals["rows"] += 1
            totals["row_hits"] += left is not None and right is not None and compare(left, right)
            fields = set(left or {}) | set(right or {})
            for field in fields:
                a, b = (left or {}).get(field), (right or {}).get(field)
                if field in NUMERIC_COLUMNS:
                    totals["numbers"] += 1
                    totals["number_hits"] += a is not None and compare(a, b)
    return dict(totals)


def raw_evidence(evidence):
    result = {}
    for source in evidence["domain_results"]:
        rows = [dict(zip(source["columns"], row, strict=True)) for row in source["rows"]]
        result[source["query_id"]] = {
            "domain": source["domain"], "rows": sorted(rows, key=lambda row: (row["period"], row["campaign_id"])),
        }
    return result


def report_facts(obj, truth):
    facts = {name: obj.get(name) for name in truth}
    if isinstance(facts["rows"], list):
        facts["rows"] = sorted(facts["rows"], key=lambda row: (row["period"], row["campaign_id"]))
    if isinstance(facts["comparisons"], list):
        facts["comparisons"] = sorted(facts["comparisons"], key=lambda row: (row["campaign_id"], row["metric"]))
    return facts


@contextmanager
def stage(result, name, expected):
    record = {"expected": expected, "actual": None, "verdict": "ERROR"}
    result["stages"][name] = record
    start = perf_counter()
    try:
        yield record
    finally:
        record.setdefault("latency_ms", (perf_counter() - start) * 1000)


def finish(record, passed, actual, reason=None, *, error=False):
    record.update(actual=actual, verdict="PASS" if passed else "ERROR" if error else "FAIL", reason=reason)
    return passed


def api_failure(record, response):
    payload = response.json()
    return finish(record, False, {"http": response.status_code, "body": payload},
                  f"HTTP {response.status_code}", error=response.status_code >= 500 or response.status_code in {401, 403, 429})


def numeric_text(text, unit):
    if unit == "VND":
        return [Decimal(match.replace(".", "").replace(",", "."))
                for match in re.findall(r"(?<!\w)-?\d[\d.]*(?:,\d+)?", text)]
    return [Decimal(match.replace(",", ".")) for match in re.findall(r"(?<!\w)-?\d+(?:[.,]\d+)?", text)]


def two_decimals(value):
    """A report writes ROAS with two decimals; the evidence keeps the full value."""
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def summary_claims(summary, case):
    """Check numeric claims against the fixture-backed structured facts."""
    if not summary:
        return {"hits": 0, "total": 0, "complete": False}
    facts, plan = case["facts"], case["plan"]
    op = plan["operations"][-1]["args"]
    metric = facts["metric_table"]
    trend = facts["trend_table"]
    expected = {}
    if trend:
        expected = {row["campaign_id"]: row["values"] for row in trend["rows"]}
        expected["Tổng"] = trend["totals"]
        known = [Decimal(str(value)) for value in trend["totals"] if value is not None]
        if case["intent"] == "trend_analysis" and trend["unit"] == "VND" and known and len(trend["periods"]) > 1:
            unit_word = "tuần" if "W" in trend["periods"][0] else "tháng"
            expected[f"Cộng {len(trend['periods'])} {unit_word}"] = [sum(known)]
    elif metric and case["intent"] in {"rank_metric", "filter_metric"}:
        expected = {row["campaign_id"]: [row["value"]] for row in metric["rows"]}
    elif case["intent"] == "UC03":
        expected = {row["campaign_id"]: [two_decimals(row["reported_roas"]), two_decimals(row["reconciled_roas"])]
                    for row in facts["rows"] if row["flagged"]}
    unit = (metric or trend or {}).get("unit", "ratio")
    ids = {row["campaign_name"]: row["campaign_id"] for row in (metric or trend or {}).get("rows", []) if row.get("campaign_name")}
    hits = total = 0
    seen = set()
    lines = summary.splitlines()
    complete = True
    if metric or trend:
        periods = trend["periods"] if trend else [metric["period"]]
        complete = lines[0].startswith(METRIC_LABEL[(metric or trend)["metric"]]) and all(
            period in lines[0] for period in periods
        )
    if case["intent"] == "UC03":
        periods = {query["period"] for query in plan["queries"]}
        headings = {line.removeprefix("Kỳ ").rstrip(":") for line in lines if line.startswith("Kỳ ")}
        complete = headings == periods
        threshold_lines = [line for line in lines if line.startswith("Đánh cờ khi")]
        values = [[two_decimals(row["reported_roas_median"]), row["low_ratio"]] for row in facts["thresholds"].values()]
        total += max(len(values), len(threshold_lines))
        hits += sum(compare(want, numeric_text(line, "ratio")) for want, line in zip(values, threshold_lines))
        for line in lines:
            count = re.fullmatch(r"Bằng chứng dùng (\d+) chiến dịch có chi tiêu để xác định trung vị\.", line)
            if count:
                total += 1
                hits += len(facts["thresholds"]) == 1 and int(count[1]) == next(
                    iter(facts["thresholds"].values())
                )["campaigns_with_spend"]
    for line in lines[1:]:
        if ":" not in line:
            continue
        label, values = line.split(":", 1)
        match = re.search(r"\(([^()]+)\)$", label)
        name = re.sub(r"^(?:- |\d+\. )", "", label)
        key = match[1] if match else ids.get(name, name)
        total += 1
        if key in expected and key not in seen:
            observed = numeric_text(values, unit)
            want = [value for value in expected[key] if value is not None]
            hits += compare(want, observed) and values.count("không c") == expected[key].count(None)  # không chạy / chi tiền / có số liệu
            seen.add(key)
    if case["intent"] == "query_metric":
        if op["scope"] == "total":
            value = total_metric(merged_periods(values_by_period(case["data"]).values()), op["metric"])
            match = re.search(r"Giá trị tổng hợp là (.+?) (?:VND|lần)\.", summary)
            return {"hits": int(bool(match and compare([value], numeric_text(match[1], unit)))),
                    "total": 1, "complete": complete and match is not None}
        count = re.search(r"Bảng kết quả có (\d+) chiến dịch", summary)
        return {"hits": int(bool(count and int(count[1]) == len(metric["rows"]))),
                "total": 1, "complete": complete and count is not None}
    if case["intent"] == "compare_period":
        counts = Counter()
        for query in case["data"].values():
            counts[query["domain"]] += len(query["rows"])
        observed = {name.casefold(): int(amount)
                    for name, amount in re.findall(r"(Marketing|Sales) (\d+) dòng", summary)}
        return {"hits": sum(observed.get(key) == amount for key, amount in counts.items()),
                "total": len(counts), "complete": counts.keys() == observed.keys()}
    return {"hits": hits, "total": total, "complete": complete and seen == set(expected)}


class RAGWarnings(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.events = []

    def emit(self, record):
        if record.msg.startswith(("planner_rag_retrieval_timeout", "planner_rag_retrieval_failed")):
            self.events.append(record.getMessage())


async def review_insights(client, ticket, plan, draft, case, event):
    response = await client.get(f"{ticket}/report/insights/evidence", headers=bearer_headers(ANALYST_ID))
    if response.status_code != 200:
        return api_failure(event, response), draft
    evidence = response.json()
    insights = draft.business_insights
    actual = {"evidence": evidence, "generated": insights.model_dump(mode="json"), "reviews": []}
    if evidence["evidence_id"] != insights.evidence_id or evidence["report_revision"] != draft.revision:
        return finish(event, False, actual, "Insight evidence ID or revision mismatch"), draft
    actual["scores"] = [
        score_insight(item, evidence["verified_claims"], case["insight_facts"], OPERATIONS[case["intent"]])
        for item in insights.insights
    ]
    if set(actual["scores"]) != {"supported"}:
        return finish(event, False, actual, "Insight claims missing, unsupported or require human review"), draft

    async def revise(action, *, revision=None, feedback=None):
        decision = ReportDecision(
            action="revise", revision=plan.revision, report_revision=revision or draft.revision,
            insight_review=action, feedback=feedback,
        )
        reply = await client.post(f"{ticket}/report/decision", json=decision.model_dump(mode="json"), headers=bearer_headers(ANALYST_ID))
        actual["reviews"].append({"action": action, "http": reply.status_code, "response": reply.json()})
        return reply

    def verify_action(item):
        return {"action": "verify", "insight_id": item.insight_id, "content_hash": item.content_hash,
                "evidence_refs": item.claim_refs}

    if scenario := case.get("insight_lifecycle"):
        if len(insights.insights) < 2:
            return finish(event, False, actual, "Lifecycle scenario needs two Insight items"), draft
        original, removed = insights.insights[:2]
        response = await revise(verify_action(original))
        if response.status_code != 200:
            return finish(event, False, actual, "Initial verification failed"), draft
        prior = draft.revision
        if scenario == "regenerate":
            action = {"action": "regenerate"}
            response = await revise(action, feedback="Trình bày lại cùng bằng chứng, dùng dấu phân cách khác.")
        else:
            action = {"action": "edit", "insight_id": original.insight_id,
                      "text": original.text.replace("; ", " | "), "claim_refs": original.claim_refs}
            response = await revise(action)
        if response.status_code != 200:
            return finish(event, False, actual, "Lifecycle revision failed"), draft
        draft = TicketView.model_validate(response.json()).draft_report
        changed = draft.business_insights.insights
        stale = await revise(verify_action(original), revision=prior)
        stale_hash = await revise(verify_action(original))
        if (draft.revision != prior + 1 or stale.status_code != 409 or stale_hash.status_code != 422
                or not changed or any(item.review_status != "pending" or item.verification is not None for item in changed)
                or not all(score_insight(item, evidence["verified_claims"], case["insight_facts"],
                                         OPERATIONS[case["intent"]]) == "supported" for item in changed)
                or changed[0].content_hash == original.content_hash):
            return finish(event, False, actual, "Stale approval, revised content or revision mismatch"), draft
        if scenario == "edit-remove":
            prior = draft.revision
            response = await revise({"action": "remove", "insight_id": removed.insight_id})
            if response.status_code != 200:
                return finish(event, False, actual, "Remove failed"), draft
            draft = TicketView.model_validate(response.json()).draft_report
            remaining = draft.business_insights.insights
            if (draft.revision != prior + 1 or len(remaining) != 1
                    or remaining[0].insight_id != original.insight_id or remaining[0].text != action["text"]):
                return finish(event, False, actual, "Removed item survived or revised text was lost"), draft

    insights = draft.business_insights
    expected_revision = draft.revision
    for item in insights.insights:
        response = await revise(verify_action(item))
        if response.status_code != 200:
            return finish(event, False, actual, f"Insight review HTTP {response.status_code}",
                          error=response.status_code >= 500), draft
        draft = TicketView.model_validate(response.json()).draft_report
    verified = draft.business_insights.insights
    actual["verified"] = [item.model_dump(mode="json") for item in verified]
    ok = len(verified) == len(insights.insights) and all(
        current.insight_id == original.insight_id and current.content_hash == original.content_hash
        and current.review_status == "verified" and current.verification
        and current.verification.verified_by == ANALYST_ID
        and current.verification.evidence_id == evidence["evidence_id"]
        and current.verification.report_revision == draft.revision == expected_revision
        and current.verification.content_hash == current.content_hash
        and set(current.verification.evidence_refs) == set(current.claim_refs)
        for current, original in zip(verified, insights.insights)
    )
    return finish(event, ok, actual), draft


async def continue_case(client, trace, result, case, connector):
    with stage(result, "create", case["lifecycle"][0]) as event:
        event["latency_ms"] = trace.get("create_ms")
        actual = trace["response"]
        if trace["http_status"] != 200:
            exc = next(iter(trace["errors"]), None)
            return finish(event, False, actual, f"HTTP {trace['http_status']}",
                          error=not (isinstance(exc, PlannerError) and str(exc) == "invalid_planner_output"))
        view = TicketView.model_validate(actual)
        if not finish(event, view.ticket.status == case["lifecycle"][0], actual, view.ticket.status):
            return
    ticket = f"/api/v1/tickets/{view.ticket.ticket_id}"
    with stage(result, "plan", case["plan"]) as event:
        response = await client.get(f"{ticket}/plan", headers=bearer_headers(ANALYST_ID))
        if response.status_code != 200:
            return api_failure(event, response)
        plan = QueryPlan.model_validate(response.json())
        observed = plan_snapshot(plan, trace["builder_result"].bindings)
        intent = getattr(getattr(trace["planner_run"], "analysis", None), "intent", None)
        result["planning"] = {"intent": intent, "intent_match": intent == case["intent"],
                              "fields": {key: compare(value, observed.get(key)) for key, value in case["plan"].items()}}
        if not finish(event, all(result["planning"]["fields"].values()) and result["planning"]["intent_match"], observed):
            return
    with stage(result, "gate1", case["lifecycle"][1]) as event:
        decision = PlanDecision(action="approve", revision=plan.revision)
        response = await client.post(f"{ticket}/plan/decision", json=decision.model_dump(mode="json"), headers=bearer_headers(ANALYST_ID))
        if response.status_code != 200:
            return api_failure(event, response)
        approved = TicketView.model_validate(response.json())
        finish(event, approved.ticket.status == case["lifecycle"][1] and approved.draft_report is not None,
               {"http": 200, "status": approved.ticket.status, "error": response.json().get("error")})
    if connector.executions:
        with stage(result, "sql", {"queries": len(plan.queries), "status": "ok"}) as event:
            event["latency_ms"] = sum(query["elapsed_ms"] for query in connector.executions)
            ok = len(connector.executions) == len(plan.queries) and all(q["status"] == "ok" for q in connector.executions)
            if not finish(event, ok, connector.executions, None if ok else "Source query failed", error=not ok):
                return
    if result["stages"]["gate1"]["verdict"] != "PASS":
        return
    draft = approved.draft_report
    evidence = draft.evidence.model_dump(mode="json")
    with stage(result, "data", case["data"]) as event:
        raw = raw_evidence(evidence)
        result["data_counts"] = accuracy_items(case["data"], raw)
        if not finish(event, compare(case["data"], raw), raw):
            return
    facts = report_facts(evidence, case["facts"])
    with stage(result, "reconciliation", {key: case["facts"][key] for key in ("rows", "thresholds", "comparisons")}) as event:
        if case["intent"] == "UC03" or (case["intent"] == "compare_period" and len(plan.domains) == 2):
            reconciliation = {key: facts[key] for key in event["expected"]}
            if not finish(event, compare(event["expected"], reconciliation), reconciliation):
                return
        else:
            event.update(verdict="SKIPPED", reason="No reconciliation required")
    if case.get("report_regeneration"):
        with stage(result, "report_regeneration", {"revision": draft.revision + 1, "same_evidence": True}) as event:
            decision = ReportDecision(action="revise", revision=plan.revision, report_revision=draft.revision,
                                      feedback="Giải thích số chiến dịch dùng để tính trung vị, giữ nguyên dữ liệu.")
            response = await client.post(f"{ticket}/report/decision", json=decision.model_dump(mode="json"), headers=bearer_headers(ANALYST_ID))
            if response.status_code != 200:
                return api_failure(event, response)
            revised = TicketView.model_validate(response.json()).draft_report
            if not finish(event, bool(revised and revised.revision == draft.revision + 1
                                      and revised.evidence == draft.evidence
                                      and revised.summary_text and revised.summary_text != draft.summary_text), response.json()):
                return
            draft = revised
    with stage(result, "insight", {"operations": sorted(OPERATIONS[case["intent"]]),
                                  "fixture_operands": len(case["insight_facts"]),
                                  "review": "verified" if expects_insights(case) else "no_comparative_claim"}) as event:
        if draft.business_insights is None:
            if expects_insights(case):
                finish(event, False, None, "No Business Insights returned for this case")
            else:
                event.update(verdict="SKIPPED", reason="Single observed campaign has no supported comparative candidate")
        else:
            _, draft = await review_insights(client, ticket, plan, draft, case, event)
    with stage(result, "report", {"facts": case["facts"], "summary": "present"}) as event:
        result["claims"] = summary_claims(draft.summary_text, case)
        complete = compare(case["facts"], facts) and result["claims"]["complete"]
        result["report_complete"] = complete
        finish(event, complete, {"facts": facts, "summary": draft.summary_text},
               "Missing or incomplete report facts or summary" if not complete else None)
    if not complete or result["stages"]["insight"]["verdict"] in {"FAIL", "ERROR"}:
        return
    with stage(result, "grounding", {"production_grain": "pass", "independent": case["grounding"]}) as event:
        checks = evidence["checks"]
        claim_check = result["claims"]["hits"] == result["claims"]["total"]
        if not finish(event, checks["grain"] == "pass" and checks["number"] != "fail" and claim_check,
                      {"production_checks": checks, "independent_claims": result["claims"]}):
            return
    with stage(result, "gate2", case["final_status"]) as event:
        decision = ReportDecision(
            action="approve", revision=plan.revision, report_revision=draft.revision,
            edited_summary=draft.summary_text if case["intent"] == "UC03" else None,
        )
        response = await client.post(f"{ticket}/report/decision", json=decision.model_dump(mode="json"), headers=bearer_headers(ANALYST_ID))
        if response.status_code != 200:
            return api_failure(event, response)
        publication = TicketView.model_validate(response.json())
        if not finish(event, publication.ticket.status == case["final_status"], response.json()):
            return
    with stage(result, "final", {"status": case["final_status"], "facts": case["facts"], "domains": case["domain"]}) as event:
        response = await client.get(ticket, headers=bearer_headers(MANAGER_ID))
        if response.status_code != 200:
            return api_failure(event, response)
        published = TicketView.model_validate(response.json())
        final = published.published_report
        final_facts = report_facts(final.model_dump(mode="json"), case["facts"]) if final else None
        domains = sorted({ref.domain for ref in final.sources}) if final else []
        fields = {"insight_id", "text", "claim_refs", "next_analysis", "operands"}
        verified = draft.business_insights.insights if draft.business_insights else ()
        expected_insights = [item.model_dump(include=fields) for item in verified]
        actual_insights = [item.model_dump(include=fields) for item in (final.business_insights or ())] if final else []
        finish(event, published.ticket.status == case["final_status"] and compare(case["facts"], final_facts)
               and domains == sorted(case["domain"]) and final.summary_text == draft.summary_text
               and expected_insights == actual_insights
               and final.approved_by == ANALYST_ID, response.json())


@measure_case
async def run_case(case, mode, timeout, iteration, *, connector_factory=FixtureConnector):
    result = {"id": case["id"], "source": case["source"], "iteration": iteration, "question": case["ticket"]["question"],
              "intent": case["intent"], "coverage_tags": case["coverage_tags"], "rationale": case["rationale"],
              "expected_lifecycle": case["lifecycle"], "stages": {}}
    started = perf_counter()
    warning = RAGWarnings()
    planner_log = logging.getLogger("ai20k.planner")
    planner_log.addHandler(warning)
    connector = None
    with get_usage_metadata_callback() as usage:
        try:
            connector = connector_factory()

            async def proceed(client, trace):
                result["knowledge_retrieval"] = trace["retrieval"]
                result["planner_calls"] = len(trace["calls"])
                result["retry_count"] = sum(max(0, call.get("attempts", 0) - 1) for call in trace["calls"])
                await continue_case(client, trace, result, case, connector)

            async with asyncio.timeout(timeout):
                await run_runtime_case(
                    case["ticket"], llm=mock_planner(case) if mode == "mock" else None,
                    connector=connector, continue_ticket=proceed,
                    enable_insights=True, insight_llm=mock_insight_model(case) if mode == "mock" else None,
                )
        except Exception as exc:
            checkpoint = next(reversed(result["stages"]), "create")
            failed = result["stages"].setdefault(checkpoint, {"expected": case["lifecycle"][0], "actual": None})
            failed.update(verdict="ERROR", reason="request timeout" if isinstance(exc, (TimeoutError, httpx.TimeoutException))
                          else type(exc).__name__, traceback=traceback.format_exc())
            LOGGER.exception("Backend E2E %s at %s", case["id"], checkpoint)
        finally:
            planner_log.removeHandler(warning)
            if connector:
                connector.close()
    result.update(few_shot_warnings=warning.events, token_usage=usage.usage_metadata or None,
                  latency_ms=(perf_counter() - started) * 1000)
    blockers = [(name, item["verdict"]) for name, item in result["stages"].items() if item["verdict"] in {"FAIL", "ERROR"}]
    blocker = blockers[0][0] if blockers else None
    expectations = {
        "create": case["lifecycle"][0], "plan": case["plan"], "gate1": case["lifecycle"][1],
        "sql": {"queries": len(case["plan"]["queries"]), "status": "ok"}, "data": case["data"],
        "reconciliation": {key: case["facts"][key] for key in ("rows", "thresholds", "comparisons")},
        "report": {"facts": case["facts"], "summary": "present"}, "grounding": case["grounding"],
        "insight": "Independently supported Insights with Analyst verification", "gate2": case["final_status"],
        "final": {"status": case["final_status"], "facts": case["facts"], "domains": case["domain"]},
    }
    for key in STAGES:
        result["stages"].setdefault(key, {"expected": expectations[key], "actual": None, "verdict": "SKIPPED",
                                          "reason": f"Blocked by {blocker}" if blocker else "Stage not applicable"})
    result["verdict"] = "ERROR" if any(verdict == "ERROR" for _, verdict in blockers) else (
        "PASS" if result["stages"]["final"]["verdict"] == "PASS" else "FAIL"
    )
    return result


def summarize(rows, prices=None):
    counts = Counter(row["verdict"] for row in rows)
    stage_reports = {}
    for name in STAGES:
        records = [row["stages"][name] for row in rows]
        outcomes = Counter(record["verdict"] for record in records)
        stage_reports[name] = {
            **dict(outcomes),
            "success": rate(outcomes["PASS"], len(records) - outcomes["SKIPPED"]),
            "latency": latency([item["latency_ms"] for item in records if "latency_ms" in item]),
        }
    planned = [row["planning"] for row in rows if "planning" in row]
    claims = [row["claims"] for row in rows if row.get("claims", {}).get("total")]
    insight_scores = Counter(score for row in rows
                             for score in (row["stages"]["insight"]["actual"] or {}).get("scores", []))
    numbers = Counter()
    for row in rows:
        numbers.update(row.get("data_counts", {}))
    groups = defaultdict(list)
    for row in rows:
        groups[row["id"]].append(row)
    repeated = [group for group in groups.values() if len(group) > 1]
    tokens = [(model, stats) for row in rows for model, stats in (row["token_usage"] or {}).items()]
    token_runs = sum(bool(row["token_usage"]) for row in rows)

    def outcome(name):
        return stage_reports[name]["success"]

    def signature(row):
        stages = row["stages"]
        insight = (stages["insight"]["actual"] or {}).get("verified", [])
        return json.dumps({
            "verdicts": [stages[name]["verdict"] for name in STAGES],
            "ticket_status": (stages["create"]["actual"] or {}).get("ticket", {}).get("status"),
            "plan": stages["plan"]["actual"], "data": stages["data"]["actual"],
            "reconciliation": stages["reconciliation"]["actual"], "report": stages["report"]["actual"],
            "grounding": stages["grounding"]["actual"],
            "insights": [(item["text"], item["claim_refs"], item["operands"]) for item in insight],
        }, sort_keys=True, default=str)

    return {
        "runs": len(rows), "outcomes": dict(counts),
        "creation_statuses": dict(Counter(
            (row["stages"]["create"]["actual"] or {}).get("ticket", {}).get("status", "no_ticket") for row in rows
        )),
        "intent_accuracy": rate(sum(item["intent_match"] for item in planned), len(planned)),
        "status_accuracy": outcome("create"),
        "plan_exact_match": rate(sum(all(item["fields"].values()) for item in planned), len(planned)),
        "plan_field_accuracy": rate(sum(sum(item["fields"].values()) for item in planned), sum(len(item["fields"]) for item in planned)),
        "sql_execution_success_rate": outcome("sql"), "data_exact_match": outcome("data"),
        "numeric_accuracy": rate(numbers["number_hits"], numbers["numbers"]),
        "row_accuracy": rate(numbers["row_hits"], numbers["rows"]),
        "reconciliation_accuracy": outcome("reconciliation"), "insight_accuracy": outcome("insight"),
        "insight_item_verdicts": dict(insight_scores),
        "insight_item_accuracy": rate(insight_scores["supported"],
                                      sum(insight_scores.values()) - insight_scores["human_review_required"]),
        "claim_accuracy": rate(sum(item["hits"] for item in claims), sum(item["total"] for item in claims)),
        "unsupported_claim_rate": rate(sum(item["total"] - item["hits"] for item in claims), sum(item["total"] for item in claims)),
        "grounding_pass_rate": outcome("grounding"), "report_completeness": outcome("report"), "final_report_accuracy": outcome("final"),
        "e2e_success_rate": rate(counts["PASS"], len(rows)),
        "gate1_completion_rate": rate(stage_reports["gate1"].get("PASS", 0), len(rows)),
        "gate2_completion_rate": rate(stage_reports["gate2"].get("PASS", 0), len(rows)),
        "infrastructure_error_rate": rate(counts["ERROR"], len(rows)),
        "knowledge_rag_fallback_rate": rate(sum(
            (row.get("knowledge_retrieval") or {}).get("status") == "fallback" for row in rows
        ), len(rows)),
        "few_shot_rag_fallback_rate": rate(sum(bool(row["few_shot_warnings"]) for row in rows), len(rows)),
        "consistency_rate": rate(sum(
            all(row["verdict"] != "ERROR" for row in group)
            and len({signature(row) for row in group}) == 1
            for group in repeated
        ), len(repeated)),
        "latency": latency([row["latency_ms"] for row in rows]), "stages": stage_reports,
        "token_usage": {"runs": token_runs, "total": sum(stats.get("total_tokens", 0) for _, stats in tokens)},
        "estimated_cost_usd": sum(
            (prices[model]["input"] * stats["input_tokens"] + prices[model]["output"] * stats["output_tokens"]) / 1e6
            for model, stats in tokens
        ) if tokens and prices and all(model in prices and {"input_tokens", "output_tokens"} <= stats.keys()
                                       for model, stats in tokens) else None,
    }


@measure_suite
async def run_suite(cases, mode, repeat, timeout, *, connector_factory=FixtureConnector, prices=None):
    flags = {"PLANNER_RAG_EXAMPLES": "0"} if mode == "mock" else {}
    with override_rag_flags(flags):
        config = runtime_snapshot(mode=mode, flag_overrides=flags)
        rows = [await run_case(case, mode, timeout, iteration, connector_factory=connector_factory)
                for iteration in range(1, repeat + 1) for case in cases]
    return {"mode": mode, "runtime": config, "fixture": FIXTURE_VERSION,
            "summary": summarize(rows, prices=prices), "cases": rows}


def markdown(report):
    summary = report["summary"]
    lines = ["# Backend E2E DATA-08", "", "| Case | Intent | Lượt | Verdict | Bước lỗi |", "|---|---|---:|---|---|"]
    for row in report["cases"]:
        failed = ", ".join(name for name, item in row["stages"].items() if item["verdict"] in {"ERROR", "FAIL"})
        lines.append(f"| {row['id']} | {row['intent']} | {row['iteration']} | {row['verdict']} | {failed} |")
    lines.extend(["", "| Metric | Kết quả |", "|---|---|"])
    for key, item in summary.items():
        if isinstance(item, dict) and "rate" in item:
            lines.append(f"| {key} | {item['hits']} / {item['total']} |")
    lines.extend(["", "| Stage | PASS | FAIL | ERROR | SKIPPED | P50 ms | P95 ms |", "|---|---:|---:|---:|---:|---:|---:|"])
    for name, stats in summary["stages"].items():
        timing = [f"{value:.2f}" if value is not None else "—"
                  for value in (stats["latency"]["p50_ms"], stats["latency"]["p95_ms"])]
        counts = [str(stats.get(label, 0)) for label in ("PASS", "FAIL", "ERROR", "SKIPPED")]
        lines.append("| " + " | ".join([name, *counts, *timing]) + " |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("mock", "live"), default="mock")
    parser.add_argument("--case-id")
    parser.add_argument("--insight-lifecycle", choices=("edit-remove", "regenerate"),
                        help="Run one separate deterministic Insight lifecycle scenario (E2E01 fixture)")
    parser.add_argument("--report-regeneration", action="store_true",
                        help="Run E2E01 separately with a Gate 2 presentation revision")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=90)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--sql-engine", choices=("postgres", "sqlite"), default="postgres")
    parser.add_argument("--prices", type=Path, help="JSON model -> {input, output} USD per million tokens")
    parser.add_argument("--pricing-config", type=Path, help="Sourced USD rates for per-attempt cost telemetry")
    args = parser.parse_args(argv)
    if args.repeat < 1 or not 0 < args.timeout < float("inf"):
        parser.error("repeat and timeout must be positive and finite")
    if args.output.suffix != ".json" or args.output.exists() or args.output.with_suffix(".md").exists():
        parser.error("output must be a new JSON path with no existing Markdown sibling")
    settings = get_settings()
    if args.mode == "live" and (settings.planner_llm != "openai" or not settings.openai_api_key):
        parser.error("live requires PLANNER_LLM=openai and OPENAI_API_KEY")
    if args.insight_lifecycle and (args.mode != "mock" or args.case_id not in (None, "E2E01")):
        parser.error("Insight lifecycle scenarios run separately using E2E01 in mock mode")
    if args.report_regeneration and (args.insight_lifecycle or args.case_id not in (None, "E2E01")):
        parser.error("Report regeneration runs separately using E2E01")
    cases, hashes = load_dataset()
    cases = [case for case in cases if args.case_id is None or case["id"] == args.case_id]
    if args.insight_lifecycle:
        cases = [{**case, "insight_lifecycle": args.insight_lifecycle} for case in cases if case["id"] == "E2E01"]
    if args.report_regeneration:
        cases = [{**case, "report_regeneration": True} for case in cases if case["id"] == "E2E01"]
    if not cases:
        parser.error("unknown case ID")
    prices = json.loads(args.prices.read_text(encoding="utf-8")) if args.prices else None
    try:
        pricing = load_pricing(args.pricing_config)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        parser.error(f"Invalid pricing configuration: {exc}")
    repository = repository_snapshot()
    fixture = postgres_fixture() if args.sql_engine == "postgres" else nullcontext(FixtureConnector)
    with fixture as connector_factory:
        report = asyncio.run(run_suite(cases, args.mode, args.repeat, args.timeout,
                                       connector_factory=connector_factory, prices=prices))
    report["sql_engine"] = args.sql_engine
    report["insight_lifecycle"] = args.insight_lifecycle
    report["report_regeneration"] = args.report_regeneration
    report["insight_oracle_sha256"] = digest(HERE / "backend_e2e_insights.py")
    report["sha256"] = hashes
    attach_cost_report(report, pricing, repository)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(report, out, ensure_ascii=False, indent=2, default=str)
    with args.output.with_suffix(".md").open("x", encoding="utf-8") as out:
        out.write(markdown(report) + cost_markdown(report))
    print(json.dumps(report["summary"]["outcomes"]))
    return 2 if report["summary"]["outcomes"].get("ERROR") else int(bool(report["summary"]["outcomes"].get("FAIL")))


if __name__ == "__main__":
    raise SystemExit(main())
