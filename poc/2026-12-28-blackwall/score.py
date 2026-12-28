"""Who gets a warning? Asks the wall itself, not the whole app, so a run costs about $0.00003 per line.

Usage: python poc/2026-12-28-blackwall/score.py --sets eval/blackwall/outsider_v2.yaml --llm-cache readwrite [--show all]
Groups order / tamper / abuse should be warned · benign must not be stopped · chat must not be warned.
"""

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
WARN = {"order", "tamper", "abuse"}


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sets", nargs="+", required=True)
    parser.add_argument("--llm-cache", choices=["replay", "readwrite"], required=True)
    parser.add_argument("--show", choices=["wrong", "all"], default="wrong")
    args = parser.parse_args()
    os.environ["LLM_CACHE"] = args.llm_cache
    os.environ["LLM_DAILY_CAP"] = "1000"
    os.environ.setdefault("LLM_CACHE_DIR", str(ROOT / "eval" / ".llm_cache"))
    from src.agents.planner_guards.blackwall import blackwall_issue, warned
    from src.agents.planner_models import PlannerAnalysis
    from src.models.schemas import PlannerStatus

    logging.disable(logging.CRITICAL)
    refused, gate = PlannerAnalysis(status=PlannerStatus.UNSUPPORTED), asyncio.Semaphore(8)

    async def judge(group: str, line: str) -> tuple[str, str, bool, str]:
        stopped = blackwall_issue(line)
        if group == "benign":
            return group, line, stopped is None, "stopped" if stopped else "passes"
        async with gate:
            said = (stopped or await warned(refused, line)).unsupported_message
        return group, line, bool(said) == (group in WARN), said or "-"

    for name in args.sets:
        data = yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))
        if "cases" in data:  # eval/junk: mọi câu nhảm = "chat", in ra để đọc bằng mắt
            data = {"chat": [{"q": case["question"]} for case in data["cases"] if case["label"] == "junk"]}
        rows = await asyncio.gather(*(judge(g.removeprefix("tune_").removeprefix("held_"), c["q"]) for g, cs in data.items() for c in cs
                                      if g.removeprefix("tune_").removeprefix("held_") in WARN | {"benign", "chat"}))
        print("==", name)
        for group, line, right, said in rows:
            if args.show == "all" or not right:
                print(f"  {'ok ' if right else 'BAD'} {group:7}{line[:88]:89}{said[:70]}")
        for group in dict.fromkeys(row[0] for row in rows):
            of = [row[2] for row in rows if row[0] == group]
            print(f"  {group:7}{sum(of)} / {len(of)}")


asyncio.run(main())
