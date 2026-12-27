"""Count ask-backs without a button in act_eval reports. Usage: python count.py <report.json> ..."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.stdout.reconfigure(encoding="utf-8")
from src.agents.ask_back_buttons import is_prompt  # noqa: E402

total, bare = 0, {}
for path in sys.argv[1:]:
    for case in json.loads(Path(path).read_text(encoding="utf-8"))["cases"]:
        for run in case["repeats"]:
            if run["status"] != "needs_clarification":
                continue
            total += 1
            if not run["proposal"] and all(is_prompt(chip) for chip in run["chips"] or []):
                bare.setdefault(case["source_id"], [0, case["question"], run["chips"]])[0] += 1
missing = sum(n for n, *_ in bare.values())
print(f"ask-backs {total} | without a button {missing} ({missing / total:.0%})")
for name, (n, question, chips) in bare.items():
    print(f"  {name} x{n} | {question[:90]} | {chips}")
