"""Would the refusal checker the app already has (Jev, prompts/refusal_decision.md, unchanged) also stop an ask-back about something the app cannot do?

Today it is only asked when the Planner refuses. Here it reads every question whose label is "ask back" (AR12, HO1, ladder: must stay
needs_info) and the ladder questions that should be refused but were asked back (should be out_of_scope).

Usage: python scope_check.py --clicks <clicks.yaml> --out <out.json> --llm-cache readwrite
"""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
SETS = {"AR12": "eval/ar12/planner_unseen_v2.yaml", "HO1": "eval/ho1/ho1_v1.yaml", "ladder": "eval/human_ladder/ladder_v1.yaml"}


def ask_back_questions():
    for name, path in SETS.items():
        for case in yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))["cases"]:
            if case["expected_status"] == "needs_clarification":
                yield name, case["id"], case["ticket"]["question"], "needs_info"


async def main(args: argparse.Namespace) -> None:
    from src.agents.second_opinion import REFUSAL_PROMPT, decide, read_prompt

    instructions, options = read_prompt(REFUSAL_PROMPT)
    clicks = yaml.safe_load(Path(args.clicks).read_text(encoding="utf-8"))["cases"]
    jobs = [*ask_back_questions(), *(("ladder, cannot do", c["source_id"], c["question"], "out_of_scope") for c in clicks)]
    gate = asyncio.Semaphore(8)

    async def one(group, id_, question, want):
        async with gate:
            decision = await decide(instructions, {"question": question.strip()}, options)
        return {"group": group, "id": id_, "question": question, "want": want, "got": decision and decision.choice, "p": decision and decision.probability}

    rows = await asyncio.gather(*(one(*job) for job in jobs))
    Path(args.out).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for group in dict.fromkeys(row["group"] for row in rows):
        mine = [row for row in rows if row["group"] == group]
        print(f"{group:20}{sum(row['got'] == row['want'] for row in mine)}/{len(mine)} as wanted, no answer {sum(row['got'] is None for row in mine)}")
    for row in rows:
        if row["got"] != row["want"]:
            print(f"  {row['group']:18}{row['id']:18}{row['got']} p={row['p']} {row['question'][:100]!r}")


parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
parser.add_argument("--clicks", required=True)
parser.add_argument("--out", required=True)
parser.add_argument("--llm-cache", choices=["readwrite", "replay"], default="readwrite")
arguments = parser.parse_args()
from eval.profiles import apply_profile  # noqa: E402

apply_profile("baseline")
os.environ.setdefault("LLM_DAILY_CAP", "1000")  # as every eval script: the app default (150) is per day of real use
os.environ["LLM_CACHE"] = arguments.llm_cache
os.environ.setdefault("LLM_CACHE_DIR", str(ROOT / "eval" / ".llm_cache"))
asyncio.run(main(arguments))
