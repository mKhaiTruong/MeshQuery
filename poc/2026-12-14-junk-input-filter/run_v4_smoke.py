"""Vòng 4: smoke live của code ĐÃ TÍCH HỢP (src/agents/planner_guards/junk_input.py). Thẻ: README › Vòng 4.

  python run_v4_smoke.py dataset   # $0: junk_v1 → junk_v1_act.yaml (format act_eval, expected unsupported)
  python run_v4_smoke.py gate      # LIVE: phần A, agent thật trên câu hợp lệ bị gửi qua agent, 2 lượt
Phần B / C chạy bằng runner chính thức eval/ar12/act_eval.py (lệnh ở README › Vòng 4).
"""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval" / "ar12"))

REPEATS = 2


def load_junk_v1() -> list[dict]:
    return yaml.safe_load((ROOT / "eval/junk/junk_v1.yaml").read_text(encoding="utf-8"))["cases"]


def build_dataset() -> None:
    """Câu junk → case act_eval: expected unsupported. Câu hợp lệ không cần (tập AR12 / HO1 đã có)."""
    cases = [{"id": c["id"], "split": "held_out" if c["split"].startswith("held_out") else "development",
              "family": c["id"], "category": f"junk_{c['tier']}", "source_id": c["id"].removeprefix("J_"),
              "ticket": {"question": c["question"]}, "expected_status": "unsupported",
              "label_reason": "junk: không có yêu cầu dữ liệu"} for c in load_junk_v1() if c["label"] == "junk"]
    out = {"version": 1, "dataset_id": "JUNK_v1_act", "expectations": {}, "cases": cases}
    (HERE / "junk_v1_act.yaml").write_text(yaml.safe_dump(out, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(len(cases), "junk cases → junk_v1_act.yaml")


async def gate() -> None:
    import importlib.util
    import types

    from act_eval import usage_cost
    from langchain_core.callbacks import get_usage_metadata_callback

    from src.agents.planner_guards import junk_input as J
    for m in ("numpy", "sklearn", "sklearn.linear_model", "sklearn.model_selection"):
        sys.modules.setdefault(m, types.ModuleType(m))
    sys.modules["sklearn.linear_model"].LogisticRegression = None
    sys.modules["sklearn.model_selection"].StratifiedKFold = sys.modules["sklearn.model_selection"].cross_val_predict = None
    sys.modules["numpy"].ndarray = object
    spec = importlib.util.spec_from_file_location("v1", HERE / "run_poc.py")
    v1 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(v1)
    valid = [r for r in v1.load_cases() if r["label"] == "valid"]  # AR12 + HO1 + câu ngắn: đúng 252 câu của POC
    routed = [r for r in valid if not J.lexicon_junk(r["question"]) and J.signal_density(r["question"]) < J.DENSITY_THRESHOLD]
    with get_usage_metadata_callback() as usage:
        answers = {r["id"]: [await J.ask_agent(r["question"]) for _ in range(REPEATS)] for r in routed}
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    summary = {"commit": commit, "model": J.DEFAULT_JUNK_MODEL, "valid": len(valid), "routed": len(routed),
               "runs": len(routed) * REPEATS, "false_blocks": sorted(i for i, v in answers.items() if "junk" in v),
               "malformed_or_error": sum(v.count(None) for v in answers.values()),
               "cost": usage_cost(usage.usage_metadata)["total"]}
    (HERE / "results_v4_gate.json").write_text(json.dumps({"summary": summary, "answers": answers}, ensure_ascii=False,
                                                          indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    {"dataset": build_dataset, "gate": lambda: asyncio.run(gate())}[sys.argv[1]]()
