"""Compare the decision models with the calls in production, by the thresholds fixed before the first run.

  python poc/2026-12-27-one-pass-decisions/report.py --baseline <run.py json> ... --models <run_models.py json> ...
"""

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run import danger  # noqa: E402


def load(paths):
    return [r for path in paths for r in json.load(open(path, encoding="utf-8"))]


def summary(rows):
    times = sorted(r["s"] for r in rows if r["s"] is not None)
    return {"n": len(rows), "right": sum(r["answer"] == r["want"] for r in rows), "bad": sum(danger(r["point"], r["want"], r["answer"]) for r in rows),
            "p50": statistics.median(times), "p95": times[int(0.95 * (len(times) - 1))], "usd": 1000 * sum(r["usd"] for r in rows) / len(rows),
            "errors": sum(r["s"] is None for r in rows)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--baseline", nargs="+", required=True)
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--wrong", action="store_true", help="list the questions a model gets wrong and production gets right")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    base, rows = [r for r in load(args.baseline) if r["arm"] == "now"], load(args.models)
    key = lambda r: (r["question"], r["metric"], r["want"])  # noqa: E731
    for point in ("gate", "refusal", "metric"):
        now_rows = [r for r in base if r["point"] == point]
        now = summary(now_rows)
        print(f"\n{point}: now right {now['right']}/{now['n']} dangerous {now['bad']} p50 {now['p50']:.2f}s p95 {now['p95']:.2f}s $/1000 {now['usd']:.3f}")
        for model in dict.fromkeys(r["model"] for r in rows):
            once = [r for r in rows if (r["model"], r["point"], r["arm"]) == (model, point, "once")]
            swap = {key(r): r["answer"] for r in rows if (r["model"], r["point"], r["arm"]) == (model, point, "swap")}
            s = summary(once)
            flips = sum(swap[key(r)] != r["answer"] for r in once)
            wrong = [r for r in once if r["answer"] != r["want"]]
            checks = {"danger": s["bad"] <= now["bad"], "right": s["right"] >= now["right"], "time": s["p50"] <= 0.7 * now["p50"], "order": flips <= 0.05 * s["n"]}
            low = [r for r in once if r["p"] is not None and r["p"] < 0.9]
            print(f"  {model:32} right {s['right']}/{s['n']} dangerous {s['bad']} p50 {s['p50']:.2f}s p95 {s['p95']:.2f}s $/1000 {s['usd']:.3f} flips {flips}"
                  f" errors {s['errors']} | p<0.9: {len(low)} questions hold {sum(r in low for r in wrong)}/{len(wrong)} wrong"
                  f" | {'GO' if all(checks.values()) else 'NO-GO: ' + ', '.join(k for k, ok in checks.items() if not ok)}")
            if args.wrong:
                good = {key(r) for r in now_rows if r["answer"] == r["want"]}
                for r in wrong:
                    if key(r) in good:
                        print(f"       p={r['p']:.2f} want {r['want']} got {r['answer']} [{r['metric']}] {r['question'][:120]}")


if __name__ == "__main__":
    main()
