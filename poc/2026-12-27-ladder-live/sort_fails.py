"""Sort the cases of a live ladder report by what the Manager would see. Usage: python sort_fails.py <report.json> ..."""
import collections
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
cases = [case for path in sys.argv[1:] for case in json.loads(Path(path).read_text(encoding="utf-8"))["cases"]]


def kind(case: dict, run: dict) -> str:
    """danger = a plan where the label says refuse or ask, or a plan that differs from the label."""
    if run["pass"]:
        return "ok"
    if run["status"] == "awaiting_plan_approval":
        return "danger"
    return f"{case['expected']} -> {run['status']}"


table, by_style, by_intent = collections.Counter(), collections.defaultdict(collections.Counter), collections.defaultdict(list)
for case in cases:
    for run in case["repeats"]:
        what = kind(case, run)
        table[what] += 1
        by_style[case["style"]][what == "ok"] += 1
    if case["verdict"] != "PASS":
        by_intent[case["source_id"]].append(case)
print(f"{len(cases)} cases:", dict(collections.Counter(case["verdict"] for case in cases)), "| runs:", dict(table))
print({style: f"{c[True]}/{c[True] + c[False]}" for style, c in by_style.items()})
print("runs without few-shot examples:", sum(bool(run.get("few_shot_missed")) for case in cases for run in case["repeats"]))
for intent, rows in sorted(by_intent.items()):
    for case in rows:
        run = next(r for r in case["repeats"] if not r["pass"])
        said = run["message"] or json.dumps({k: v for k, v in (run["planner_analysis"] or {}).items() if k in ("intent", "metrics", "metric_scope")}, ensure_ascii=False)
        print(f"{intent} {case['style']:8}{case['verdict']:6}{kind(case, run)[:42]:43}{case['question'][:95]!r} | {str(said)[:120]} {str(run['chips'])[:70]}")
