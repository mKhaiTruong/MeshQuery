"""$0: how many recorded Planner answers break the schema, per model and day. Run from the repo root (needs the local eval/.llm_cache)."""
import json, sqlite3, sys, collections, re
sys.path.insert(0, "."); sys.stdout.reconfigure(encoding="utf-8")
from pydantic import ValidationError
from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_validation import _relocate_misplaced_fields
db = sqlite3.connect("file:eval/.llm_cache/llm_answers.sqlite?mode=ro", uri=True)
n = collections.Counter(); bad = collections.Counter()
for value, day in db.execute("select value, substr(created_at,1,10) from answers"):
    stack, contents = [json.loads(value)], set()
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            contents |= {v for k, v in x.items() if k in ("content", "text") and isinstance(v, str)}; stack += x.values()
        elif isinstance(x, list): stack += x
        elif isinstance(x, str) and x[:1] in ("{", "["):
            try: stack.append(json.loads(x))
            except ValueError: pass
    model = (re.search(r'gpt-4[\w.]*(?:-mini)?', value) or [None])[0]
    for c in contents:
        if '"intent"' not in c or '"status"' not in c: continue
        n[model, day] += 1
        try: PlannerAnalysis.model_validate_json(_relocate_misplaced_fields(c))
        except ValidationError: bad[model, day] += 1
for k in sorted(n, key=str): print(k, n[k], "rejected", bad[k])
