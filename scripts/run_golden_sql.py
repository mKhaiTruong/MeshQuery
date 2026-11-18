"""Run and verify the three DATA-08 golden cases against both databases."""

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

DEFAULT_CASES = ROOT / "golden" / "cases.yaml"
JOIN_KEYS = ("month", "region_code")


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


def _joined(by_domain: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    merged: dict[tuple[str, str], dict[str, Any]] = {}
    for rows in by_domain.values():
        for row in rows:
            key = tuple(str(row[column]) for column in JOIN_KEYS)
            target = merged.setdefault(key, {column: row[column] for column in JOIN_KEYS})
            for column, value in row.items():
                if column not in JOIN_KEYS:
                    target[column] = value
    return [merged[key] for key in sorted(merged)]


def _changes(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_region: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_region.setdefault(str(row["region_code"]), []).append(row)
    changes = []
    for region, region_rows in sorted(by_region.items()):
        ordered = sorted(region_rows, key=lambda row: row["month"])
        first, last = ordered[0], ordered[-1]
        changes.append(
            {
                "region_code": region,
                "car_revenue_change": last["car_revenue"] - first["car_revenue"],
                "ride_revenue_change": last["ride_revenue"] - first["ride_revenue"],
            }
        )
    return changes


def run(cases_path: Path = DEFAULT_CASES) -> dict[str, Any]:
    specification = yaml.safe_load(cases_path.read_text(encoding="utf-8"))
    report: dict[str, Any] = {"passed": True, "cases": []}
    with ConnectorRegistry() as connectors:
        for case in specification["cases"]:
            actual_by_domain = {}
            timings = {}
            for domain, relative_sql_path in case["queries"].items():
                sql = (ROOT / relative_sql_path).read_text(encoding="utf-8")
                result = connectors.run_query(domain, sql, params=case["params"])
                actual_by_domain[domain] = _normalise(result.rows)
                timings[domain] = result.elapsed_ms

            joined = _joined(actual_by_domain)
            passed = actual_by_domain == case["expected_by_domain"] and joined == case["expected_joined"]
            actual_changes = None
            if "expected_changes" in case:
                actual_changes = _changes(joined)
                passed = passed and actual_changes == case["expected_changes"]
            report["cases"].append(
                {
                    "id": case["id"],
                    "passed": passed,
                    "timings_ms": timings,
                    "actual_by_domain": actual_by_domain,
                    "actual_joined": joined,
                    "actual_changes": actual_changes,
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
        print("Golden SQL verification:", "PASS" if report["passed"] else "FAIL")
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
