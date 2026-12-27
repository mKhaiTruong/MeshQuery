"""Read every answer of answers.yaml with src/agents/typed_answers.py ($0). Usage: python read.py"""
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.stdout.reconfigure(encoding="utf-8")
from src.agents.typed_answers import as_button  # noqa: E402

cases = yaml.safe_load((HERE / "answers.yaml").read_text(encoding="utf-8"))["cases"]
clear = right = wrong = 0
for case in cases:
    want = case["want"]["rewrite"] if isinstance(case["want"], dict) else case["want"]
    got = as_button(case["a"], case["buttons"])
    clear += want is not None
    if got == (want or case["a"]):
        right += want is not None
        continue
    wrong += got != case["a"]
    print(f"{'WRONG' if got != case['a'] else 'missed'}  {case['a']!r} -> {got!r}, wanted {want!r}")
print(f"clear answers read {right}/{clear} | read as something not said {wrong}/{len(cases)}")
