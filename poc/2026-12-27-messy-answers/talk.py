"""Run talks.yaml through the real API with the real LLM and compare every plan with what the Manager meant.

Usage: python talk.py --out <out.json> [--talks talks.yaml] [--shard 0/4] [--repeats 2] [--llm-cache readwrite|replay]     (recordings are reused, only new prompts cost)
       python talk.py --show <part.json> ... [--talks talks.yaml]
"""
import argparse
import asyncio
import collections
import json
import os
import sys
from pathlib import Path

import yaml

ROOT, HERE = Path(__file__).resolve().parents[2], Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")


def judge(want: str, meant: dict | None, status: str, plan: dict | None) -> str:
    """ok · asks = one more question than needed · wrong = a plan that is not what was said · guess = a plan nobody asked for."""
    if plan is None:
        return "asks" if want == "ready" and status == "needs_clarification" else ("refuses" if want == "ready" else "ok")
    if want == "ask":
        return "guess"
    f = plan["params"]
    # A ROAS plan also lists the spend and revenue it divides: the metric asked for is the one its last operation names.
    args = plan["operations"][-1]["args"]
    asked = args.get("metric") or (args["metrics"][0] if len(args.get("metrics", [])) == 1 else None)
    got = {"metric": asked, "start": f.get("period_start"), "channels": f.get("channels") or [], "exclude": f.get("exclude_channels") or [], "base": f.get("compare_start")}
    same = got["metric"] == meant["metric"] and got["start"] == str(meant["start"]) and got["base"] == (str(meant["base"]) if "base" in meant else None)
    ranking = next((op["args"] for op in plan["operations"] if "limit" in op["args"]), {})
    same = same and ("rank" not in meant or [ranking.get("limit"), ranking.get("direction")] == meant["rank"])
    limit = next((op["args"] for op in plan["operations"] if "operator" in op["args"]), {})
    same = same and ("threshold" not in meant or float(limit.get("value") or 0) == meant["threshold"])
    return "ok" if same and sorted(got["channels"]) == sorted(meant.get("channels", [])) and sorted(got["exclude"]) == sorted(meant.get("exclude", [])) else "wrong"


def cases_of(talks: str) -> list[dict]:
    data = yaml.safe_load(Path(talks).read_text(encoding="utf-8"))
    return [{"id": f"{group}{i:02}", "group": group, **case} for group, items in data.items() for i, case in enumerate(items, 1)]


def show(paths: list[str], talks: str) -> None:
    meant = {case["id"]: case for case in cases_of(talks)}
    rows = [row for path in paths for row in json.loads(Path(path).read_text(encoding="utf-8"))]
    for row in rows:
        last, case = row["steps"][-1], meant[row["id"]]
        row["verdict"] = judge(case["want"], case.get("plan"), last["status"], last.get("plan")) if len(row["steps"]) > 1 or not case["a"] else "not_asked"
    table = collections.defaultdict(collections.Counter)
    for row in sorted(rows, key=lambda r: r["id"]):
        table[row["group"]][row["verdict"]] += 1
        if row["verdict"] != "ok":
            last = row["steps"][-1]
            f = (last.get("plan") or {}).get("params", {})
            said = f"{(last.get('plan') or {}).get('metrics')} {f.get('period_start')} so {f.get('compare_start')} {f.get('channels')} trừ {f.get('exclude_channels')}" if last.get("plan") else f"{last['status']}: {last['message']} {last['chips']}"
            print(f"{row['verdict']:8}{row['id']} #{row['run']} | {row['q']} | {' → '.join(row['a'])} | {said}"[:330])
    for group, counts in table.items():
        print(f"{group:8}{dict(counts)}")


async def talk(case: dict) -> list[dict]:
    from eval.planner_runtime import MANAGER_ID, bearer_headers, run_runtime_case
    from src.api.routes import USERS

    analyst = next(user.user_id for user in USERS.values() if user.role == "analyst")

    steps = []

    async def read(client, view):
        if "ticket" not in view:  # the AI could not be reached, or replay has no recording: not a verdict on the app
            return {"status": "no_answer", "message": json.dumps(view, ensure_ascii=False)[:200], "chips": []}
        error, status = view.get("error") or {}, view["ticket"]["status"]
        step = {"status": status, "message": error.get("message"), "chips": error.get("suggestions") or []}
        if status == "awaiting_plan_approval":  # the plan the Analyst gets: a confirmed proposal is planned without a new Planner run
            reply = await client.get(f"/api/v1/tickets/{view['ticket']['ticket_id']}/plan", headers=bearer_headers(analyst))
            reply.raise_for_status()
            step["plan"] = {key: reply.json()[key] for key in ("metrics", "operations", "params")}
        return step

    async def go_on(client, trace):
        view = trace["response"]
        steps.append(await read(client, view))
        for answer in case["a"]:
            if view.get("ticket", {}).get("status") != "needs_clarification":
                break
            reply = await client.post(f"/api/v1/tickets/{view['ticket']['ticket_id']}/clarification", json={"choice": answer}, headers=bearer_headers(MANAGER_ID))
            if reply.status_code != 200:
                steps.append({"status": f"http_{reply.status_code}", "message": reply.text[:200], "chips": []})
                break
            view = reply.json()
            steps.append(await read(client, view))

    await run_runtime_case({"question": case["q"], "grain": "month"}, continue_ticket=go_on)
    return steps


async def main(args: argparse.Namespace) -> None:
    from src.services.llm_cache import CACHE_SLOT

    cases = cases_of(args.talks)
    shard, of = map(int, args.shard.split("/"))
    rows = []
    for run in range(1, args.repeats + 1):
        CACHE_SLOT.set(run - 1)  # each repeat asks the LLM anew, as in act_eval
        for case in cases[shard::of]:
            steps = await talk(case)
            rows.append({"id": case["id"], "group": case["group"], "run": run, "q": case["q"], "a": case["a"], "steps": steps})
    Path(args.out).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


parser = argparse.ArgumentParser()
parser.add_argument("--out")
parser.add_argument("--talks", default=str(HERE / "talks.yaml"))
parser.add_argument("--shard", default="0/1")
parser.add_argument("--repeats", type=int, default=2)
parser.add_argument("--llm-cache", choices=["readwrite", "replay"], default="readwrite")
parser.add_argument("--show", nargs="+")
parsed = parser.parse_args()
if parsed.show:
    show(parsed.show, parsed.talks)
else:
    from eval.profiles import apply_profile

    apply_profile("baseline")
    os.environ.setdefault("LLM_DAILY_CAP", "1000")  # as every eval script: the app default (150) is per day of real use
    os.environ["LLM_CACHE"] = parsed.llm_cache
    os.environ.setdefault("LLM_CACHE_DIR", str(ROOT / "eval" / ".llm_cache"))
    os.environ.setdefault("PLANNER_RAG_EMBED_CACHE_DIR", str(ROOT / "eval" / ".embed_cache"))
    asyncio.run(main(parsed))
