"""Business comparison and metrics for the frozen Gate 1 suite."""

import json
from collections import Counter, defaultdict
from decimal import Decimal

from eval.run_ticket_semantics import latency, plan_snapshot, rate

PLAN_FIELDS = ("status", "domains", "metrics", "operations", "params", "queries")
PERIOD_KEYS = {"grain", "period_start", "period_end", "compare_start", "compare_end"}
FILTER_KEYS = {"channels", "exclude_channels", "low_ratio"}
CLARIFY = "needs_clarification"
UNSUPPORTED = "unsupported"
READY = "awaiting_plan_approval"


def canonical_plan(value):
    if value is None:
        return None
    plan = {key: value[key] for key in PLAN_FIELDS}
    plan["domains"] = sorted(plan["domains"])
    plan["metrics"] = sorted(plan["metrics"])
    plan["params"] = _normalize_channels(plan["params"])
    plan["operations"] = [
        {**op, "args": {**op["args"], "value": format(Decimal(op["args"]["value"]).normalize(), "f")}}
        if op["op"] == "filter_metric" and "value" in op["args"] else op
        for op in plan["operations"]
    ]
    queries = []
    for query in plan["queries"]:
        item = {key: val for key, val in query.items() if key != "query_id"}
        item["bindings"] = _normalize_channels(item["bindings"])
        queries.append(item)
    plan["queries"] = sorted(queries, key=lambda item: (item["period"], item["domain"], item["template_id"]))
    return plan


def _normalize_channels(params):
    return {
        **params,
        **{key: sorted(set(params[key] or [])) for key in ("channels", "exclude_channels") if key in params},
    }


def observed_plan(plan, bindings):
    return canonical_plan(plan_snapshot(plan, bindings))


def mismatches(expected, actual, path=""):
    if expected == actual:
        return []
    if isinstance(expected, dict) and isinstance(actual, dict):
        return [
            item for key in sorted(expected.keys() | actual.keys())
            for item in mismatches(expected.get(key), actual.get(key), f"{path}.{key}" if path else key)
        ]
    if isinstance(expected, list) and isinstance(actual, list) and len(expected) == len(actual):
        return [
            item for index, (want, got) in enumerate(zip(expected, actual, strict=True))
            for item in mismatches(want, got, f"{path}[{index}]")
        ]
    return [{"field": path, "expected": expected, "actual": actual}]


def score(row):
    expected, actual = row["expected"], row["actual"]
    fields = ("status", "intent", "plan") if expected["intent"] else ("status", "plan")
    differences = [
        item for key in fields for item in mismatches(expected[key], actual.get(key), key)
    ]
    if actual.get("plan_schema_valid") is False:
        differences.append({"field": "plan_schema_valid", "expected": True, "actual": False})
    if expected["plan"] is None and actual.get("plan_http_status") not in (None, 409):
        differences.append({"field": "plan_http_status", "expected": 409, "actual": actual["plan_http_status"]})
    row["mismatches"] = differences
    row["verdict"] = "ERROR" if row["error_kind"] == "infrastructure" else (
        "FAIL" if differences or row["error_kind"] else "PASS"
    )
    row["failure_reason"] = row["failure_reason"] or (
        ", ".join(item["field"] for item in differences) if differences else None
    )
    return row


def _slice(plan, field):
    if field == "dimension":
        return [(item["op"], item["args"]) for item in plan["operations"] if item["op"] in {"aggregate", "join"}]
    keys = PERIOD_KEYS if field == "period" else FILTER_KEYS
    result = {key: plan["params"][key] for key in keys}
    if field == "period":
        result["query_periods"] = [(q["domain"], q["period"]) for q in plan["queries"]]
    else:
        result["threshold"] = [
            item["args"] for item in plan["operations"] if item["op"] == "filter_metric"
        ]
    return result


def summarize(rows, *, prices=None):
    counts = Counter(row["verdict"] for row in rows)
    valid = [row for row in rows if row["verdict"] != "ERROR"]
    plans = [row for row in valid if row["expected"]["plan"] is not None]

    def statuses(expected=None, actual=None):
        return [
            row for row in valid
            if (expected is None or row["expected"]["status"] in expected)
            and (actual is None or row["actual"].get("status") in actual)
        ]

    true_clarify = len(statuses({CLARIFY}, {CLARIFY}))
    predicted_clarify = len(statuses(actual={CLARIFY}))
    expected_clarify = len(statuses({CLARIFY}))
    emitted = [row for row in valid if row["actual"].get("plan_schema_valid") is not None]
    grouped = defaultdict(list)
    for row in rows:
        grouped[row["case_id"]].append(row)
    repeated = [group for group in grouped.values() if len(group) > 1]

    def consistent(group):
        signatures = {
            json.dumps({key: row["actual"].get(key) for key in ("status", "intent", "plan")}, sort_keys=True)
            for row in group
        }
        return len(signatures) == 1 and all(row["error_kind"] is None for row in group)

    usage = [(model, stats) for row in rows for model, stats in (row["token_usage"] or {}).items()]
    usage_runs = sum(bool(row["token_usage"]) for row in rows)
    cost = None
    if usage and prices and all(model in prices and {"input_tokens", "output_tokens"} <= stats.keys()
                                for model, stats in usage):
        cost = sum(
            (stats["input_tokens"] * prices[model]["input"] + stats["output_tokens"] * prices[model]["output"])
            / 1_000_000 for model, stats in usage
        )
    return {
        "total_runs": len(rows), "valid_runs": len(valid), "errors": counts["ERROR"],
        "pass": counts["PASS"], "fail": counts["FAIL"],
        "knowledge_rag_fallback_runs": sum(
            ((row.get("runtime") or {}).get("retrieval") or {}).get("fallback_reason") in {"timeout", "error"}
            for row in rows
        ),
        "few_shot_rag_fallback_runs": sum(bool(row.get("few_shot_failures")) for row in rows),
        "by_category": {
            group: dict(Counter(row["verdict"] for row in rows if row["category"] == group))
            for group in sorted({row["category"] for row in rows})
        },
        "status_accuracy": rate(sum(row["expected"]["status"] == row["actual"].get("status") for row in valid), len(valid)),
        "intent_accuracy": rate(sum(row["expected"]["intent"] == row["actual"].get("intent") for row in plans), len(plans)),
        "metric_accuracy": rate(sum(row["expected"]["metrics"] == row["actual"].get("metrics") for row in plans), len(plans)),
        **{
            f"{field}_accuracy": rate(sum(
                row["actual"].get("plan") is not None
                and _slice(row["expected"]["plan"], field) == _slice(row["actual"]["plan"], field)
                for row in plans
            ), len(plans)) for field in ("period", "dimension", "filter")
        },
        "plan_exact_match": rate(sum(row["expected"]["plan"] == row["actual"].get("plan") for row in plans), len(plans)),
        "plan_field_accuracy": rate(sum(
            row["expected"]["plan"][field] == (row["actual"].get("plan") or {}).get(field)
            for row in plans for field in row["expected_fields"]
        ), sum(len(row["expected_fields"]) for row in plans)),
        "schema_validity_rate": rate(sum(row["actual"]["plan_schema_valid"] is True for row in emitted), len(emitted)),
        "overall_pass_rate": rate(counts["PASS"], len(rows)),
        "clarification_precision": rate(true_clarify, predicted_clarify),
        "clarification_recall": rate(true_clarify, expected_clarify),
        "clarification_f1": rate(2 * true_clarify, predicted_clarify + expected_clarify),
        "unsupported_detection_rate": rate(len(statuses({UNSUPPORTED}, {UNSUPPORTED})), len(statuses({UNSUPPORTED}))),
        "false_ready_rate": rate(len(statuses({CLARIFY, UNSUPPORTED}, {READY})), len(statuses({CLARIFY, UNSUPPORTED}))),
        "false_rejection_rate": rate(len(statuses({READY}, {CLARIFY, UNSUPPORTED})), len(plans)),
        "consistency_rate": rate(sum(map(consistent, repeated)), len(repeated)),
        "latency": latency([row["latency_ms"] for row in rows]),
        "runs_with_token_usage": usage_runs,
        "average_token_usage": sum(
            stats.get("total_tokens", stats.get("input_tokens", 0) + stats.get("output_tokens", 0))
            for _, stats in usage
        ) / usage_runs if usage_runs else None,
        "estimated_cost_usd": cost,
    }
