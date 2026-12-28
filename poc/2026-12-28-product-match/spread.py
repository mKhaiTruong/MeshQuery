"""How different must the margins of a shop's products be before one margin per campaign beats one for the whole shop? $0.

    python spread.py --shop <folder> --draws 300 --seed 7 --output results_spread.json

Orders, ads and what the ads really sold stay as they are; only the cost of each product is drawn again, evenly between
``usual - spread`` and ``usual + spread`` of its price. The answer is worked out again for every draw. ``real`` is the shop as it is.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

import measure

sys.stdout.reconfigure(encoding="utf-8")
USUAL, FEE, SPREADS = 0.45, 0.12, (0.05, 0.10, 0.20, 0.30, 0.40)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--shop", type=Path, required=True)
    parser.add_argument("--draws", type=int, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    shop, draw = measure.read(args.shop), random.Random(args.seed)
    truth = {row["sku"]: row for row in measure.rows(args.shop / "ground_truth" / "sku_that.csv")}
    revenue = {row["ma_chien_dich"]: float(row["doanh_thu_tang_them_that"]) for row in measure.rows(args.shop / "ground_truth" / "chien_dich_that.csv")}
    total, pieces, family = Counter(), Counter(), {}
    for item in shop["items"]:
        total[item.sku] += item.total
        pieces[item.sku] += item.quantity
        family[item.sku] = item.product
    extra = {sku: float(row["don_tang_them_lich_su"] or 0) for sku, row in truth.items()}
    lists = {cid: [sku for sku in skus if sku in total] for cid, skus in shop["lists"].items()}

    def compare(cost: dict[str, float]) -> dict[str, tuple[int, int, int]]:
        """Return (caught, missed, blamed) of both ways when every cost is known exactly."""
        def margin(skus) -> float:
            return 1 - FEE - sum(cost[sku] * pieces[sku] for sku in skus) / sum(total[sku] for sku in skus)

        losing = {cid for cid, skus in lists.items() if revenue[cid] * (1 - FEE) - sum(extra[sku] * cost[sku] for sku in skus) < shop["spend"][cid]}
        whole = margin(total)
        ways = {"one for the shop": {cid for cid in lists if whole * shop["claimed"][cid] < shop["spend"][cid]}, "one per campaign": {cid for cid, skus in lists.items() if margin(skus) * shop["claimed"][cid] < shop["spend"][cid]}}
        return {way: (len(called & losing), len(losing - called), len(called - losing)) for way, called in ways.items()}

    results = {"real": compare({sku: float(truth[sku]["gia_von"]) for sku in total})}
    for spread in SPREADS:
        sums: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
        for _ in range(args.draws):
            margins = {name: draw.uniform(USUAL - spread, USUAL + spread) for name in sorted(set(family.values()))}
            for way, counts in compare({sku: (1 - margins[family[sku]]) * total[sku] / pieces[sku] for sku in total}).items():
                sums[way] = [one + two for one, two in zip(sums[way], counts, strict=True)]
        results[f"±{spread:.0%}"] = {way: [round(value / args.draws, 2) for value in counts] for way, counts in sums.items()}
    print(f"phí sàn {FEE:.0%}, {args.draws} lần rút, seed {args.seed} · mỗi ô: bắt / sót / oan (trung bình mỗi shop)")
    for name, ways in results.items():
        wrong = {way: counts[1] + counts[2] for way, counts in ways.items()}
        print(f"  {name:>5}: " + " · ".join(f"{way} {' / '.join(map(str, counts))}" for way, counts in ways.items()) + f" · sai giảm {1 - wrong['one per campaign'] / wrong['one for the shop']:.0%}")
    args.output.write_text(json.dumps({"fee": FEE, "usual": USUAL, "draws": args.draws, "seed": args.seed, "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
