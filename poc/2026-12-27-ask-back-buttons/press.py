"""Press the first button of every ask-back, up to 3 answers like a Manager, through the real API with the real LLM.

Usage: python press.py <clicks.yaml> <out.json> [shard/of]   (recordings are reused, only new prompts cost)
"""
import asyncio
import json
import os
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
from eval.profiles import apply_profile  # noqa: E402

apply_profile("baseline")
os.environ["LLM_CACHE"] = os.environ.get("PRESS_CACHE", "readwrite")
os.environ.setdefault("LLM_CACHE_DIR", str(ROOT / "eval" / ".llm_cache"))
os.environ.setdefault("PLANNER_RAG_EMBED_CACHE_DIR", str(ROOT / "eval" / ".embed_cache"))
from eval.planner_runtime import MANAGER_ID, bearer_headers, run_runtime_case  # noqa: E402
from src.agents.ask_back_buttons import is_prompt  # noqa: E402


def read(view, trace):
    error, status = view.get("error") or {}, view["ticket"]["status"]
    step = {"status": status, "message": error.get("message"), "chips": error.get("suggestions") or [], "proposal": bool(error.get("proposal"))}
    if status == "awaiting_plan_approval":
        step["plan"] = trace["planner_run"].analysis.model_dump(mode="json", exclude={"suggestions", "domains", "status"}, exclude_none=True)
    return step


async def press(question):
    steps = []

    async def go_on(client, trace):
        view = trace["response"]
        steps.append({"answer": None, **read(view, trace)})
        for _ in range(3):
            last = steps[-1]
            buttons = [chip for chip in last["chips"] if not is_prompt(chip)]
            if last["status"] != "needs_clarification" or not (last["proposal"] or buttons):
                break
            body = {"confirm": True} if last["proposal"] else {"choice": buttons[0]}
            reply = await client.post(f"/api/v1/tickets/{view['ticket']['ticket_id']}/clarification", json=body, headers=bearer_headers(MANAGER_ID))
            if reply.status_code != 200:
                steps.append({"answer": body, "status": f"http_{reply.status_code}", "message": reply.text[:200], "chips": [], "proposal": False})
                break
            view = reply.json()
            steps.append({"answer": body.get("choice", "Yes"), **read(view, trace)})

    await run_runtime_case({"question": question, "grain": "month"}, continue_ticket=go_on)
    return steps


async def main():
    cases = yaml.safe_load(Path(sys.argv[1]).read_text(encoding="utf-8"))["cases"]
    shard, of = map(int, (sys.argv[3] if len(sys.argv) > 3 else "0/1").split("/"))
    rows = [{"id": case["source_id"], "question": case["question"].split("\n")[0], "steps": await press(case["question"].split("\n")[0])}
            for case in cases[shard::of]]
    Path(sys.argv[2]).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


asyncio.run(main())
