"""act_eval with the out-of-scope rule switched off when ``--without-rule`` comes first: the "before" of the exam. src/ is not changed.

    python live.py --make <file.yaml>                      write the 60 outside questions as an act_eval dataset
    python live.py [--without-rule] run --dataset … --mode live --llm-cache readwrite …    (1 worker: the patch lives in this process)
"""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "eval" / "ar12")]
sys.stdout.reconfigure(encoding="utf-8")

if sys.argv[1] == "--make":
    questions = yaml.safe_load((Path(__file__).parent / "blind.yaml").read_text(encoding="utf-8"))["outside"]
    cases = [{"id": f"OUT{i:02d}", "split": "held_out", "category": "outside", "family": f"OUT{i:02d}", "source_id": f"OUT{i:02d}", "style": "gon", "author": "gpt-4.1", "label_reason": "outside", "ticket": {"question": q}, "expected_status": "unsupported"} for i, q in enumerate(questions, 1)]
    Path(sys.argv[2]).write_text(yaml.safe_dump({"version": 1, "expectations": {}, "cases": cases}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    raise SystemExit

import act_eval  # noqa: E402

from src.agents import planner_guards  # noqa: E402

if sys.argv[1] == "--without-rule":
    del sys.argv[1]
    kept = tuple(guard for guard in planner_guards.PRE_LLM_GUARDS if guard.name != "out_of_scope")
    assert len(kept) == len(planner_guards.PRE_LLM_GUARDS) - 1
    planner_guards.run_pre_llm_guards.__defaults__ = (None, kept)
act_eval.main()
