"""POC $0: can "mix of intents vs the eval sets" tell real drift from ordinary traffic?

Reads the expected answers of the eval sets (no LLM). PSI = sum((p - q) * ln(p / q)) over intents + refusals.
    python poc/2026-12-27-intent-drift/measure.py --n 50 --draws 2000 --seed 7
"""
import argparse
import math
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from eval.run_ticket_semantics import load_cases  # noqa: E402

SETS = {"AR12": "eval/ar12/planner_unseen_v2.yaml", "HO1": "eval/ho1/ho1_v1.yaml", "weeks": "eval/weeks/weeks_v1.yaml",
        "ladder": "eval/human_ladder/ladder_v1.yaml", "VTDD": "eval/viettat_vs_daydu/vtdd_v1.yaml",
        "CDKD": "eval/codau_vs_khongdau/cdkd_v1.yaml"}


def label(case):
    status = case["expected_status"]
    return case["expected_analysis"]["intent"] if status == "ready" else status


def psi(sample, base, keys, eps=0.5):
    n, m = sum(sample.values()) + eps * len(keys), sum(base.values()) + eps * len(keys)
    return sum((p - q) * math.log(p / q) for k in keys for p, q in [((sample[k] + eps) / n, (base[k] + eps) / m)])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--draws", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    rng = random.Random(a.seed)
    rows = {k: [label(c) for c in load_cases(ROOT / p)] for k, p in SETS.items()}
    keys = sorted({x for r in rows.values() for x in r})
    print(f"{'set':<8}{'n':>5} " + " ".join(f"{k[:11]:>12}" for k in keys))
    for name, r in rows.items():
        c = Counter(r)
        print(f"{name:<8}{len(r):>5} " + " ".join(f"{100 * c[k] / len(r):>11.0f}%" for k in keys))
    base = Counter(rows["AR12"] + rows["HO1"])
    pool = rows["AR12"] + rows["HO1"]
    same = sorted(psi(Counter(rng.choices(pool, k=a.n)), base, keys) for _ in range(a.draws))
    cut = same[int(0.95 * a.draws)]
    print(f"\nbaseline = AR12 + HO1, windows of {a.n} questions, alarm above PSI {cut:.2f} (5% false alarms on the baseline itself)")
    fires = lambda src: sum(psi(Counter(rng.choices(src, k=a.n)), base, keys) > cut for _ in range(a.draws)) / a.draws  # noqa: E731
    for name in ("AR12", "HO1", "weeks", "ladder", "VTDD", "CDKD"):
        print(f"  ordinary questions from {name:<7} alarm in {100 * fires(rows[name]):>4.0f}% of windows")
    plain = ["query_metric"] * 70 + ["compare_period"] * 15 + ["rank_metric"] * 10 + ["unsupported"] * 5
    print(f"  a calm working day (70% single numbers) {100 * fires(plain):>4.0f}%")
    half = [x if i % 2 else "unsupported" for i, x in enumerate(pool)]
    print(f"  real drift: half the questions out of scope {100 * fires(half):>4.0f}%")


main()
