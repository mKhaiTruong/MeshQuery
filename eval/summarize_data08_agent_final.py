"""Join B09 fixture definitions with recorded pytest and bounded live artifacts."""

import argparse
import json
from collections import Counter
from pathlib import Path
from xml.etree.ElementTree import parse

ROOT = Path(__file__).resolve().parent
CASES = ROOT / "data08_agent_final_cases.json"
RESULTS = ROOT / "results"
PYTEST_XML = "data08_agent_final_pytest.xml"


def pytest_index(path: Path) -> dict[str, dict]:
    """Index local JUnit output produced by the evaluation's own pytest run."""
    if not path.is_file():
        return {}
    records = {}
    for item in parse(path).iter("testcase"):
        classname, name = item.attrib["classname"], item.attrib["name"]
        nodeid = f"{classname.replace('.', '/')}.py::{name}"
        if nodeid in records:
            raise ValueError(f"Duplicate testcase: {nodeid}")
        for label, status in (("error", "FAIL"), ("failure", "FAIL"), ("skipped", "SKIPPED")):
            outcome = item.find(label)
            if outcome is not None:
                records[nodeid] = {
                    "status": status,
                    "actual": {
                        "pytest_outcome": label,
                        "detail": outcome.get("message", ""),
                    },
                }
                break
        else:
            records[nodeid] = {
                "status": "PASS",
                "actual": {"pytest_outcome": "passed", "assertions": "passed", "payload_logged": False},
            }
    return records


def live_result(case: dict, path: Path) -> dict:
    if not path.is_file():
        return {"status": "BLOCKED", "actual": {"detail": "No recorded live artifact."}}
    data = json.loads(path.read_text(encoding="utf-8"))
    analysis = data["b02"].get("analysis") or {}
    build = data["b03"]
    plan = build.get("query_plan") or {}
    params = plan.get("params") or {}
    queries = plan.get("queries") or []
    validation = build.get("validation") or {}
    ast_checks = validation.get("sql_ast") if isinstance(validation.get("sql_ast"), list) else []
    explain_checks = validation.get("explain") if isinstance(validation.get("explain"), list) else []
    postgres_required = case.get("validator") == "postgres"
    expected_validator = "postgres" if postgres_required else "fake"
    intent_correct = analysis.get("intent") == case["intent"]
    actual = {
        "intent": analysis.get("intent"),
        "intent_correct": intent_correct if analysis else None,
        "input_matches": all(data["ticket"].get(key) == case.get(key) for key in ("question", "period_hint")),
        "analysis_status": analysis.get("status"),
        "analysis_metrics": analysis.get("metrics"),
        "attempts": data["b02"].get("attempts"),
        "period_start": params.get("period_start"),
        "compare_start": params.get("compare_start"),
        "domains": plan.get("domains"),
        "query_count": len(queries),
        "build_status": build.get("status"),
        "plan_status": plan.get("status"),
        "validator": build.get("validator"),
        "postgresql_validation": build.get("postgresql_validation"),
        "rows_scanned": {query["query_id"]: query["est_cost"]["rows_scanned"] for query in queries},
        "error": data["b02"].get("error") or build.get("error"),
    }
    plan_correct = (
        actual["input_matches"]
        and analysis.get("status") == "ready"
        and build.get("status") == "ready"
        and plan.get("status") == "awaiting_approval"
        and actual["validator"] == expected_validator
        and all(actual[key] == case[key] for key in ("period_start", "compare_start", "query_count"))
        and sorted(plan.get("domains") or []) == sorted(case["domains"])
        and sorted(analysis.get("metrics") or []) == sorted(case["metrics"])
        and all(query["kind"] == "template" for query in queries)
        and (
            not postgres_required
            or (
                actual["postgresql_validation"] == "passed"
                and Counter(check["domain"] for check in ast_checks)
                == Counter(domain for domain, _ in {(query["domain"], query["sql"]) for query in queries})
                and len(explain_checks) == len(queries)
                and all(check["status"] == "passed" for check in (*ast_checks, *explain_checks))
                and {check["query_id"]: check["rows_scanned"] for check in explain_checks} == actual["rows_scanned"]
            )
        )
    )
    actual["plan_matches_expected"] = plan_correct
    return {"status": "PASS" if intent_correct and plan_correct else "FAIL", "actual": actual}


def summarize(results: Path) -> dict:
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    index = pytest_index(results / PYTEST_XML)
    rows = []
    for case in cases:
        if nodeid := case.get("nodeid"):
            result = index.get(
                nodeid, {"status": "BLOCKED", "actual": {"detail": "Testcase absent from recorded pytest XML."}}
            )
            evidence = {"artifact": PYTEST_XML, "nodeid": nodeid}
        else:
            result = live_result(case, results / case["artifact"])
            evidence = {"artifact": case["artifact"]}
        rows.append(
            {
                **{key: case[key] for key in ("id", "category", "type", "input", "expected")},
                **result,
                "evidence": evidence,
            }
        )
    matrix = {}
    for group in ("positive", "negative", "negative_provenance"):
        test = f"tests/test_services/test_report_generator.py::test_grounding_evaluation_{group}"
        matrix[group] = dict(
            Counter(item["status"] for node, item in index.items() if node == test or node.startswith(test + "["))
        )
    targeted = {}
    for tag in ("plan", "revision", "handling", "grounding_positive", "grounding_negative", "safety"):
        targeted[tag] = dict(
            Counter(row["status"] for case, row in zip(cases, rows, strict=True) if tag in case.get("metrics", []))
        )
    return {
        "counts": {
            status: sum(row["status"] == status for row in rows) for status in ("PASS", "FAIL", "SKIPPED", "BLOCKED")
        },
        "pytest_counts": dict(Counter(item["status"] for item in index.values())),
        "targeted": targeted,
        "grounding_matrix": matrix,
        "cases": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=RESULTS)
    args = parser.parse_args()
    summary = summarize(args.results)
    output = args.results / "data08_agent_final_case_results.json"
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: value for key, value in summary.items() if key != "cases"}, indent=2))
    return int(bool(summary["counts"]["FAIL"] or summary["counts"]["BLOCKED"]))


if __name__ == "__main__":
    raise SystemExit(main())
