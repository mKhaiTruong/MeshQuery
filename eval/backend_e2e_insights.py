"""Independent fixture facts and a deterministic Insight scoring rubric."""

import json
import re
from decimal import ROUND_HALF_UP, Decimal

from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableLambda

from eval.backend_e2e_fixture import THRESHOLD, merged_periods, metric_rows, total_metric, values_by_period

TOLERANCE = Decimal("0.00000001")
OPERATIONS = {
    "query_metric": {"difference", "contribution_share", "assertion"},
    "compare_period": {"difference", "assertion"},
    "rank_metric": {"ranking", "difference", "comparison", "assertion"},
    "filter_metric": {"threshold", "threshold_relation", "assertion"},
    "trend_analysis": {"endpoint_change", "reversal", "trend", "assertion"},
    "UC03": {"roas_gap", "assertion", "threshold", "uc03_condition"},
}


def number(value):
    return Decimal(str(value)) if value is not None else None


def independent_facts(case):
    """Index all verifiable operands by kind, subject, metric and exact period tuple."""
    raw = values_by_period(case["data"])
    plan, report = case["plan"], case["facts"]
    args = plan["operations"][-1]["args"]
    periods = tuple(dict.fromkeys(query["period"] for query in plan["queries"]))
    facts = {}

    def add(kind, metric, subject, windows, value, unit=None, *, state=None):
        facts[kind, metric, subject, tuple(windows)] = (
            value, unit or ("ratio" if metric.endswith("_roas") else "VND"), state,
        )

    def add_metric(kind, metric, span, rows):
        for row in rows:
            add(kind, metric, row["campaign_id"], span, row["value"])

    table = report["metric_table"]
    if table:
        metric = table["metric"]
        add_metric("metric_value", metric, periods, table["rows"])
        combined = merged_periods(raw.values())
        if case["intent"] == "query_metric":
            companion = {"ad_spend": "attributed_revenue", "attributed_revenue": "ad_spend"}.get(metric)
            for name in (metric, companion):
                if name:
                    add("total", name, "all_campaigns", periods, total_metric(combined, name))
                    add_metric("metric_value", name, periods, metric_rows(combined, name))
        if case["intent"] == "rank_metric":
            for rank, row in enumerate(table["rows"], 1):
                add("rank", metric, row["campaign_id"], periods, rank, "position")
        if case["intent"] == "filter_metric":
            add("filter_threshold", metric, "matched_campaigns", periods, number(args["value"]))
            add("match_count", metric, "matched_campaigns", periods, len(table["rows"]), "count")
        if case["intent"] in {"rank_metric", "filter_metric"}:
            retained = {row["campaign_id"] for row in table["rows"]}
            add_metric("excluded_value", metric, periods, [
                row for row in metric_rows(combined, metric) if row["campaign_id"] not in retained
            ])
    trend = report["trend_table"]
    if trend:
        for period in trend["periods"]:
            metric = trend["metric"]
            add_metric("metric_value", metric, (period,), metric_rows(raw[period], metric))
            add("total", metric, "all_campaigns", (period,), total_metric(raw[period], metric))
    if case["intent"] == "compare_period":
        for metric in args["metrics"]:
            for kind, period, field in (("base_value", args["base"], "base_value"),
                                        ("target_value", args["target"], "target_value")):
                if report["comparisons"] is None:
                    add_metric(kind, metric, (period,), metric_rows(raw[period], metric))
                else:
                    for row in report["comparisons"]:
                        add(kind, metric, row["campaign_id"], (period,), row[field])
    if case["intent"] == "UC03":
        for row in report["rows"]:
            period, campaign = row["period"], row["campaign_id"]
            for metric in ("reported_roas", "reconciled_roas"):
                state = "undefined" if not row["ad_spend"] else (
                    "imputed_zero" if metric == "reconciled_roas" and campaign not in raw[period]["sales"] else "observed"
                )
                add("metric_value", metric, campaign, (period,), row[metric], state=state)
            if row["ad_spend"]:
                add("uc03_flag", "reconciled_roas", row["campaign_id"], (row["period"],), row["flagged"], "boolean")
        for period, threshold in report["thresholds"].items():
            for kind, metric, value, unit in (
                ("median", "reported_roas", threshold["reported_roas_median"], "ratio"),
                ("low_ratio", "reconciled_roas", threshold["low_ratio"], "ratio"),
                ("eligible_count", "reported_roas", threshold["campaigns_with_spend"], "count"),
            ):
                add(kind, metric, "campaigns_with_spend", (period,), value, unit)
    return facts


def close(left, right):
    if left is None or right is None or isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    return abs(number(left) - number(right)) <= TOLERANCE


def verify_claim(claim, facts, allowed):
    """Validate operand identity, value, unit and the claimed relation or calculation."""
    op = claim.get("operation")
    relation = claim.get("relation")
    operands = claim.get("operands", [])
    if op not in allowed or not operands:
        return False
    values = []
    for operand in operands:
        key = (operand["kind"], operand["metric"], operand["subject"], tuple(operand["periods"]))
        if key not in facts:
            return False
        value, unit, *states = facts[key]
        measure = operand.get("measure", {})
        supplied = operand.get("decision") if unit == "boolean" else measure.get("value")
        if operand["unit"] != unit or not close(value, supplied):
            return False
        if states and states[0] and measure.get("state") != states[0]:
            return False
        values.append(number(value) if unit != "boolean" else value)
    expected = claim.get("expected", {}).get("value")
    if op == "assertion":
        if len(values) != 1 or relation != "asserts":
            return False
        return close(values[0], claim.get("expected_decision") if isinstance(values[0], bool) else expected)
    if None in values:
        return False
    if op in {"difference", "endpoint_change", "roas_gap"}:
        if len(values) != 2:
            return False
        delta = values[1] - values[0] if op == "endpoint_change" else values[0] - values[1]
        return relation == "difference" and close(delta, expected)
    if op == "contribution_share":
        return len(values) == 2 and bool(values[1]) and relation == "share" and close(
            (values[0] / values[1]).quantize(Decimal(".000001"), rounding=ROUND_HALF_UP), expected,
        )
    if op == "ranking":
        return relation == "ordered_before" and len(values) >= 2 and sorted(set(values)) == values
    if op == "reversal":
        if len(values) != 3:
            return False
        a, b, c = values
        return (relation == "peak" and b > max(a, c)) or (relation == "trough" and b < min(a, c))
    if op == "trend":
        return relation == "eq" and len(set(values)) == 1
    if op in {"threshold", "threshold_relation", "uc03_condition", "comparison"}:
        if len(values) not in {2, 3}:
            return False
        boundary = values[1] * values[2] if len(values) == 3 else values[1]
        return relation in THRESHOLD and THRESHOLD[relation](values[0], boundary)
    return False


RELATIONS = {
    "asserts": "ghi nhận", "difference": "chênh lệch", "share": "tỷ trọng", "ordered_before": "xếp trước",
    "peak": "đỉnh", "trough": "đáy", "eq": "bằng", "lt": "thấp hơn", "gt": "cao hơn",
    "lte": "không quá", "gte": "ít nhất",
}


def claim_fields(claim):
    """Machine-checkable statements with independently verified operands and results."""
    fields = []
    for operand in claim["operands"]:
        value = operand.get("decision", operand.get("measure", {}).get("value"))
        values = "không xác định" if value is None else str(value)
        state = operand.get("measure", {}).get("state", "observed")
        limit = f" ({state})" if state != "observed" else ""
        fields.append(f"{operand['subject']} {operand['metric']} {'/'.join(operand['periods'])} = {values} {operand['unit']}{limit}")
    result = claim.get("expected", {}).get("value")
    relation = RELATIONS[claim["relation"]]
    fields.append(relation if result is None else f"{relation} {result}")
    return fields


def score_insight(item, catalog, facts, allowed):
    """Check controlled claim text. Route free prose to human review instead of accepting it."""
    refs = item.claim_refs
    try:
        claims = [catalog[ref] for ref in refs]
        if not refs or not all(verify_claim(claim, facts, allowed) for claim in claims):
            return "unsupported_evidence"
    except (ArithmeticError, TypeError, KeyError, ValueError, IndexError):
        return "invalid_evidence"
    if re.search(r"\b(?:do đó|gây ra|dẫn đến|nhờ vào|nguyên nhân)\b", item.text, re.IGNORECASE):
        return "unsupported_causal_attribution"

    def normalize(text):
        text = re.sub(r"\s+", " ", text).strip().casefold()
        text = re.sub(r"(?<![\w-])(-?\d+)[.,](\d+)(?![\w-])",
                      lambda m: format(Decimal(f"{m[1]}.{m[2]}").normalize(), "f"), text)
        return text.replace("đứng trước", "xếp trước").replace("tỉ trọng", "tỷ trọng")

    expected = [normalize(field) for claim in claims for field in claim_fields(claim)]
    actual = [normalize(field) for field in re.split(r"\s*[;|]\s*", item.text.rstrip(". "))]
    if len(claims) == 1 and claims[0]["operation"] == "contribution_share" and not item.next_analysis:
        claim = claims[0]
        operand = claim["operands"][0]
        share = re.fullmatch(
            r"([\w-]+) chiếm (\d+(?:[.,]\d+)?)% (chi phí quảng cáo|doanh thu marketing) "
            r"(?:trong tập chiến dịch|của tập chiến dịch) kỳ ([\w-]+)\.?", item.text.strip(), re.IGNORECASE,
        )
        if share:
            subject, value, metric, period = share.groups()
            metric_id = {"chi phí quảng cáo": "ad_spend", "doanh thu marketing": "attributed_revenue"}[metric.casefold()]
            precision = len(re.split(r"[.,]", value)[-1]) if "." in value or "," in value else 0
            percentage = (number(claim["expected"]["value"]) * 100).quantize(
                Decimal(1).scaleb(-precision), rounding=ROUND_HALF_UP,
            )
            return "supported" if (
                subject.casefold() == operand["subject"].casefold() and metric_id == operand["metric"]
                and [period] == list(operand["periods"]) and percentage == Decimal(value.replace(",", "."))
            ) else "unsupported_text"
    if sorted(expected) != sorted(actual) or item.next_analysis:
        return "human_review_required"
    return "supported"


def expects_insights(case):
    """A single observed campaign has no contribution/difference claim in query_metric."""
    table = case["facts"]["metric_table"]
    return not (case["intent"] == "query_metric" and table and len(table["rows"]) == 1
                and table["rows"][0]["value"] is not None)


def mock_insight_model(case):
    facts = case["insight_facts"]
    allowed = OPERATIONS[case["intent"]]

    def generate(messages):
        payload = json.loads(messages[-1].content)
        items = [
            {"text": (" | " if payload.get("analyst_feedback") else "; ").join(claim_fields(claim)), "claim_refs": [key]}
            for key, claim in payload["verified_claims"].items() if verify_claim(claim, facts, allowed)
        ]
        return AIMessage(content=json.dumps({"insights": items[:2]}, ensure_ascii=False))

    return RunnableLambda(generate)
