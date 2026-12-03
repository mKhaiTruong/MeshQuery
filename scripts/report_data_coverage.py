"""Report observed month coverage through the existing read-only Marketing/Sales connectors.

This is a C-to-A handoff, not a new API or a guarantee that a period is completely loaded.
Sales coverage follows attributed completed orders, never the dates of their refunds.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.services.db_connectors import ConnectorRegistry  # noqa: E402

DATE_BASIS = {"marketing": "ad_spend.spend_date", "sales": "orders.order_date"}


def summarise(domain: str, rows: list[dict]) -> dict:
    """Summarise nonempty months; explicitly retain gaps between the first and last observed month."""
    periods = sorted(row["period"] for row in rows)
    missing = []
    if periods:
        year, month = map(int, periods[0].split("-"))
        while (period := f"{year:04d}-{month:02d}") <= periods[-1]:
            if period not in periods:
                missing.append(period)
            year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return {
        "date_basis": DATE_BASIS[domain],
        "row_scope": "all spend rows" if domain == "marketing" else "completed orders with attribution",
        "first_date": min((row["first_date"] for row in rows), default=None),
        "last_date": max((row["last_date"] for row in rows), default=None),
        "nonempty_months": periods,
        "missing_months_between_bounds": missing,
        "months": rows,
    }


def run() -> dict:
    report = {
        "generated_at": datetime.now(UTC).isoformat(),
        "coverage_kind": "observed_rows_not_ingestion_completeness",
        "domains": {},
    }
    with ConnectorRegistry() as connectors:
        for domain in DATE_BASIS:
            sql = (ROOT / "golden" / "sql" / f"{domain}_data_coverage.sql").read_text(encoding="utf-8")
            report["domains"][domain] = summarise(domain, connectors.run_query(domain, sql).rows)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Optional JSON evidence file (otherwise stdout only)")
    args = parser.parse_args()
    payload = json.dumps(run(), ensure_ascii=False, indent=2, default=str) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(payload, encoding="utf-8")
    else:
        print(payload, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
