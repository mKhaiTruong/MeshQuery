"""Second turn: every ask-back that got new buttons, with its first button pressed (the app joins the answer as a new line).

Usage: python make_clicks.py <out.yaml> <before.json> <after.json> [<before.json> <after.json> ...]
"""
import json
import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from src.agents.ask_back_buttons import is_prompt  # noqa: E402

cases = []
for before, after in zip(sys.argv[2::2], sys.argv[3::2]):
    old = {case["source_id"]: case for case in json.loads(Path(before).read_text(encoding="utf-8"))["cases"]}
    for case in json.loads(Path(after).read_text(encoding="utf-8"))["cases"]:
        for was, now in zip(old[case["source_id"]]["repeats"], case["repeats"]):
            if was["chips"] == now["chips"]:
                continue
            button = next(chip for chip in now["chips"] if not is_prompt(chip))
            cases.append({"id": f"CLICK_{case['source_id']}", "source_id": case["source_id"], "group": "click", "style": "click",
                          "question": f"{case['question']}\n{button}", "expected": "ready"})
            break
Path(sys.argv[1]).write_text(yaml.safe_dump({"cases": cases}, allow_unicode=True, sort_keys=False), encoding="utf-8")
print(len(cases), "clicks")
