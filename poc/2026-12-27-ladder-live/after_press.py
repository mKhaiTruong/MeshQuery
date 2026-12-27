"""Where questions the app cannot answer end up once the Manager presses buttons. Usage: python after_press.py <press.py output> ..."""
import collections
import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
rows = [row for path in sys.argv[1:] for row in json.loads(Path(path).read_text(encoding="utf-8"))]
ends = collections.Counter()
for row in sorted(rows, key=lambda r: r["id"]):
    last = row["steps"][-1]
    ends[last["status"]] += 1
    plan, pressed = last.get("plan"), " → ".join(str(step["answer"]) for step in row["steps"][1:]) or "(no button)"
    filters = (plan or {}).get("filters", {})
    end = f"PLAN {plan.get('intent')} {plan.get('metrics')} {filters.get('period_start')}..{filters.get('period_end')} {filters.get('channels') or ''}" if plan else last["status"]
    print(f"{row['id'][3:]:13}{row['question'][:78]!r:82}{pressed[:90]:92}{end}")
print(f"{len(rows)} questions:", dict(ends))
