"""Does a low probability point at the wrong answers? python poc/2026-12-27-one-pass-decisions/confidence.py <json> ..."""

import json
import sys

sys.stdout.reconfigure(encoding="utf-8")
for path in sys.argv[1:]:
    rows = [r for r in json.load(open(path, encoding="utf-8")) if r["arm"] in ("once", "mini") and r.get("p") is not None]
    for point, arm in sorted({(r["point"], r["arm"]) for r in rows}):
        mine = [r for r in rows if (r["point"], r["arm"]) == (point, arm)]
        wrong = [r for r in mine if r["answer"] != r["want"]]
        for line in (0.7, 0.9, 0.99, 0.999):
            low = [r for r in mine if r["p"] < line]
            print(f"{point} {arm} p<{line}: {len(low)}/{len(mine)} questions, holds {sum(r in low for r in wrong)}/{len(wrong)} wrong")
        for r in sorted(wrong, key=lambda r: r["p"])[:12]:
            print(f"   p={r['p']:.3f} want {r['want']} got {r['answer']} [{r['metric']}] {r['question'][:110]}")
