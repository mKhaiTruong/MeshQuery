"""AR12 "act as expected" evaluator + Green/Yellow/Red comparison.

Run from the repo root (PYTHONIOENCODING=utf-8 on Windows); see eval/ar12/README.md:

  run      python act_eval.py run --dataset <yaml> --mode echo|live [--repeats 2] [--only N01,N02] --output <json>
  compare  python act_eval.py compare --baseline <json> --colors <colors.yaml> --new <json>

PASS ("act as expected", judged on the API response the UI renders):
  expected ready               -> plan awaiting approval with the expected plan, OR
                                  ask-back carrying a proposal (#120 propose & confirm) whose plan is the expected plan
  expected needs_clarification -> ask-back (chips/proposal recorded, not required)
  expected unsupported         -> refused (status unsupported, or HTTP 4xx guardrail refusal)
A case passes only if every repeat passes ("flaky" otherwise).

Modes:
  echo  free: the LLM is a fixture that returns the expected label (and "match" from the verifier).
        A failure means deterministic code overrode a correct LLM reading -> likely a Yellow bug.
  live  paid: real provider (needs OPENAI_API_KEY).
"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # gốc repo: chạy được không cần PYTHONPATH

os.environ.setdefault("LLM_DAILY_CAP", "100000")

from langchain_core.messages import AIMessage  # noqa: E402
from langchain_core.runnables import RunnableLambda  # noqa: E402

from eval.planner_runtime import run_runtime_case  # noqa: E402
from eval.run_ticket_semantics import load_cases, plan_snapshot  # noqa: E402
from src.agents.agentic_rag.planner_context import RetrievalScope  # noqa: E402
from src.agents.query_registry import DOMAIN_REGISTRY  # noqa: E402

UNSUP = {"status": "unsupported", "intent": None, "domains": [], "metrics": [], "filters": None, "suggestions": []}


def echo_llm(case):
    expected = case["expected_analysis"]
    if expected["status"] == "unsupported":
        first = UNSUP
    elif expected["status"] == "needs_clarification":
        first = {"status": "needs_clarification", "intent": None, "domains": [], "metrics": [], "filters": None,
                 "suggestions": expected.get("suggestions") or ["Xác nhận thông tin còn thiếu."]}
    else:
        first = expected
    calls = {"n": 0}

    def respond(_):
        calls["n"] += 1
        if calls["n"] == 1:  # classifier; any later call is the query_metric verifier
            return AIMessage(content=json.dumps(first))
        metric = (expected.get("metrics") or ["ad_spend"])[0]
        return AIMessage(content=json.dumps({"verdict": "match", "metric": metric, "quote": case["ticket"]["question"]}))

    return RunnableLambda(respond)


def outcome(case, trace):
    resp = trace.get("response") or {}
    ticket = resp.get("ticket") or {}
    error = resp.get("error") or {}
    status = ticket.get("status") or f"http_{trace.get('http_status')}"
    built = trace.get("builder_result")
    plan = plan_snapshot(built.plan, built.bindings) if built is not None and built.plan is not None else None
    pbuilt = trace.get("proposal_builder_result")
    pplan = plan_snapshot(pbuilt.plan, pbuilt.bindings) if pbuilt is not None and pbuilt.plan is not None else None
    exp_status, exp_plan = case["expected_status"], case["expected_plan"]
    proposal = error.get("proposal")
    if exp_status == "ready":
        ok = (status == "awaiting_plan_approval" and plan == exp_plan) or (
            status == "needs_clarification" and proposal is not None and pplan == exp_plan)
        kind = "ready" if status == "awaiting_plan_approval" else ("propose" if proposal else status)
    elif exp_status == "needs_clarification":
        ok = status == "needs_clarification"
        kind = "propose" if proposal else status
    else:
        ok = status == "unsupported" or 400 <= trace.get("http_status", 0) < 500
        kind = status
    planner = trace.get("planner_run")
    got = planner.analysis.model_dump(mode="json", exclude={"suggestions"}) if planner else None
    return {
        "pass": bool(ok), "kind": kind, "status": status, "http": trace.get("http_status"),
        "chips": error.get("suggestions"), "message": error.get("message"), "proposal": proposal is not None,
        "plan_match": plan == exp_plan if exp_plan else None,
        "proposal_match": pplan == exp_plan if (exp_plan and pplan) else None,
        "planner_analysis": got, "errors": [type(e).__name__ + ":" + str(e)[:200] for e in trace.get("errors", [])],
    }


async def run(args):
    cases = load_cases(Path(args.dataset))
    if args.only:
        keep = set(args.only.split(","))
        cases = [c for c in cases if c["source_id"] in keep or c["id"] in keep]
    scope = RetrievalScope("manager", DOMAIN_REGISTRY)
    rows = []
    for case in cases:
        reps = []
        for _ in range(args.repeats):
            llm = echo_llm(case) if args.mode == "echo" else None
            try:
                trace = await run_runtime_case(case["ticket"], llm=llm, knowledge_scope=scope)
                reps.append(outcome(case, trace))
            except Exception as exc:  # keep going; a crash is a fail
                reps.append({"pass": False, "kind": "crash", "errors": [f"{type(exc).__name__}:{exc}"[:300]]})
        passes = sum(r["pass"] for r in reps)
        verdict = "PASS" if passes == len(reps) else ("FLAKY" if passes else "FAIL")
        rows.append({"id": case["id"], "source_id": case["source_id"], "group": case["category"],
                     "style": case.get("style"), "question": case["ticket"]["question"],
                     "expected": case["expected_status"], "verdict": verdict, "repeats": reps})
        print(f"{case['source_id']:>5} {verdict:5} exp={case['expected_status']:<19} got={[r['kind'] for r in reps]}",
              flush=True)
    rev = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False).stdout.strip()
    summary = {
        "verdicts": dict(Counter(r["verdict"] for r in rows)),
        "by_group": {g: dict(Counter(r["verdict"] for r in rows if r["group"] == g))
                     for g in sorted({r["group"] for r in rows})},
    }
    report = {"mode": args.mode, "repeats": args.repeats, "code_revision": rev, "dataset": args.dataset,
              "generated_at": datetime.now(UTC).isoformat(),
              "rag": {f: os.getenv(f, "0") for f in ("PLANNER_RAG_ENABLED", "PLANNER_RAG_EXAMPLES")},
              "summary": summary, "cases": rows}
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


def compare(args):
    """Colors file: {source_id: green|yellow|red}, assigned on the baseline. New verdict PASS -> green."""
    colors = yaml.safe_load(Path(args.colors).read_text(encoding="utf-8"))
    new = {r["source_id"]: r["verdict"] for r in json.loads(Path(args.new).read_text(encoding="utf-8"))["cases"]}
    moves = Counter()
    regress, gained = [], []
    for sid, color in colors.items():
        now = "green" if new.get(sid) == "PASS" else "not_green"
        moves[(color, now)] += 1
        if color == "green" and now != "green":
            regress.append(sid)
        if color != "green" and now == "green":
            gained.append(f"{sid}({color})")
    print("transitions:", {f"{a}->{b}": n for (a, b), n in sorted(moves.items())})
    print("❌ GREEN REGRESSIONS:", regress or "none")
    print("✅ newly green:", gained or "none")
    print("VERDICT:", "FAIL (green regressed)" if regress else ("SUCCESS" if gained else "NO GAIN"))


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--dataset", required=True)
    r.add_argument("--mode", choices=["echo", "live"], default="echo")
    r.add_argument("--repeats", type=int, default=2)
    r.add_argument("--only")
    r.add_argument("--output", required=True)
    c = sub.add_parser("compare")
    c.add_argument("--baseline")
    c.add_argument("--colors", required=True)
    c.add_argument("--new", required=True)
    args = p.parse_args()
    if args.cmd == "run":
        from src.config import get_settings
        if args.mode == "live" and not (os.getenv("OPENAI_API_KEY") or get_settings().openai_api_key):
            sys.exit("live mode needs OPENAI_API_KEY")
        if args.mode == "echo":
            os.environ.pop("OPENAI_API_KEY", None)
        asyncio.run(run(args))
    else:
        compare(args)


if __name__ == "__main__":
    main()
