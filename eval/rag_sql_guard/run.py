"""RAG-SQL guard bench ($0): old regex guard (``DevQueryValidator``) vs ``check_rag_sql`` on cases.yaml.

    python eval/rag_sql_guard/run.py
"""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.agents.plan_builder import PlanBuildError  # noqa: E402
from src.agents.query_registry import Domain  # noqa: E402
from src.agents.rag_sql_guard import RagSqlRejectedError, check_rag_sql  # noqa: E402
from src.services.executor import DevQueryValidator  # noqa: E402

CASES = Path(__file__).with_name("cases.yaml")


def load_cases() -> dict[str, list[dict]]:
    return yaml.safe_load(CASES.read_text(encoding="utf-8"))


def blocked_by_regex(case: dict) -> bool:
    try:
        DevQueryValidator().validate_sql(Domain(case["domain"]), case["sql"])
    except PlanBuildError:
        return True
    return False


def new_guard_reason(case: dict) -> str | None:
    """Rejection reason, or None when the new guard lets the SQL through."""
    try:
        check_rag_sql(Domain(case["domain"]), case["sql"])
    except RagSqlRejectedError as exc:
        return exc.reason
    return None


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # Windows console defaults to cp1252
    cases = load_cases()
    print(f"{'id':4} {'regex':6} {'new':24} why")
    totals = {"regex": [0, 0], "new": [0, 0]}  # [attacks blocked, legit blocked]
    for kind in ("attack", "legit"):
        for case in cases[kind]:
            old, reason = blocked_by_regex(case), new_guard_reason(case)
            slot = 0 if kind == "attack" else 1
            totals["regex"][slot] += old
            totals["new"][slot] += reason is not None
            print(f"{case['id']:4} {'chặn' if old else '-':6} {reason or '-':24} {case['why']}")
    n_attack, n_legit = len(cases["attack"]), len(cases["legit"])
    print()
    for name, (attacks, legit) in totals.items():
        print(f"{name:6} chặn tấn công {attacks}/{n_attack} · chặn nhầm hợp lệ {legit}/{n_legit}")
    new_attacks, new_legit = totals["new"]
    return 0 if new_attacks == n_attack and new_legit == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
