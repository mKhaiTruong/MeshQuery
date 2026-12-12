"""Verify UC03 domain SQL and independent expected seed totals against two DBs."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.services.db_connectors import ConnectorRegistry  # noqa: E402

DEFAULT_CASES = ROOT / "golden" / "uc03_cases.yaml"
JOIN_KEYS = ("period", "campaign_id")


def _normalise(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: _normalise(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_normalise(item) for item in value]
    return value


def _key(row: dict[str, Any]) -> tuple[str, str]:
    return tuple(str(row[column]) for column in JOIN_KEYS)


def _index(rows: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    result = {_key(row): row for row in rows}
    if len(result) != len(rows):
        raise ValueError("Domain query returned duplicate period × campaign_id rows")
    return result


def _joined(by_domain: dict[str, list[dict[str, Any]]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    marketing = _index(by_domain["marketing"])
    sales = _index(by_domain["sales"])
    joined = []
    for key, row in sorted(marketing.items()):
        sales_row = sales.get(key)
        joined.append({**row, "reconciled_revenue": sales_row["reconciled_revenue"] if sales_row else 0})
    unmatched_sales = [row for key, row in sorted(sales.items()) if key not in marketing]
    return joined, unmatched_sales


def run(cases_path: Path = DEFAULT_CASES) -> dict[str, Any]:
    specification = yaml.safe_load(cases_path.read_text(encoding="utf-8"))
    manifest = yaml.safe_load((ROOT / specification["manifest"]).read_text(encoding="utf-8"))
    query_ids = {entry["domain"]: entry["demo_query_id"] for entry in manifest["templates"]}
    report: dict[str, Any] = {"passed": True, "cases": []}
    with ConnectorRegistry() as connectors:
        quality_sql = (ROOT / "golden/sql/check_linear_attribution.sql").read_text(encoding="utf-8")
        report["linear_attribution_issues"] = connectors.run_query("sales", quality_sql).rows
        report["passed"] = not report["linear_attribution_issues"]
        for case in specification["cases"]:
            actual_by_domain = {}
            timings = {}
            domain_results = []
            for domain, relative_sql_path in case["queries"].items():
                sql = (ROOT / relative_sql_path).read_text(encoding="utf-8")
                result = connectors.run_query(domain, sql, params=case["params"])
                actual_by_domain[domain] = _normalise(result.rows)
                timings[domain] = result.elapsed_ms
                domain_results.append({
                    "query_id": query_ids[domain],
                    "domain": domain,
                    "status": "ok",
                    "columns": result.columns,
                    "rows": [[_normalise(row[column]) for column in result.columns] for row in result.rows],
                    "elapsed_ms": round(result.elapsed_ms),
                })

            joined, unmatched_sales = _joined(actual_by_domain)
            passed = (
                actual_by_domain == case["expected_by_domain"]
                and joined == case["expected_joined"]
                and unmatched_sales == case["expected_unmatched_sales"]
            )
            report["cases"].append(
                {
                    "id": case["id"],
                    "passed": passed,
                    "timings_ms": timings,
                    "domain_results": domain_results,
                    "actual_by_domain": actual_by_domain,
                    "actual_joined": joined,
                    "unmatched_sales": unmatched_sales,
                }
            )
            report["passed"] = report["passed"] and passed
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--json", action="store_true", help="Print full JSON evidence")
    args = parser.parse_args()
    report = run(args.cases)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for case in report["cases"]:
            status = "PASS" if case["passed"] else "FAIL"
            timings = ", ".join(f"{key}={value}ms" for key, value in case["timings_ms"].items())
            print(f"{case['id']}: {status} ({timings})")
        if report["linear_attribution_issues"]:
            print("Invalid Linear attribution orders:", report["linear_attribution_issues"])
        print("Golden SQL verification:", "PASS" if report["passed"] else "FAIL")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
