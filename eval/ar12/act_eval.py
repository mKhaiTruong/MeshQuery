"""AR12 "act as expected" evaluator + Green/Yellow/Red comparison.

Run from the repo root (PYTHONIOENCODING=utf-8 on Windows); see eval/ar12/README.md:

  run      python act_eval.py run --dataset <yaml> --mode echo|live [--repeats 2] [--only N01,N02] [--max-usd 1.0] [--llm-cache readwrite|replay]
                                [--workers 4] [--strict] --output <json>
                                (--strict: exit 1 unless every case PASSes; CI runs echo AR12 + HO1 with it)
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
        --llm-cache readwrite: answers recorded in eval/.llm_cache; a re-run pays only for prompts that changed.
        --llm-cache replay: $0, no key needed, an unrecorded prompt is an error (summary.llm_cache.faithful=false,
        --strict fails). Repeat N uses recording slot N, so FLAKY cases replay as FLAKY.

Cost: every chat call (Planner, verifier, cascade) is counted per case via LangChain usage metadata:
tokens in / cached in / out per model and $ from PRICES. Embeddings (RAG question, ~20 tokens) are not counted.

Budget cap (--max-usd, live only, default $1, 0 = off): checked before each case; once the run total reaches the cap
(or a model has no price, so the cost is unknown) the run stops, the cases done so far are saved and
summary.stopped_early says why. Overshoot is at most one case.

Workers (--workers N): the cases are split round-robin over N child processes (each runs this script serially on
its share, with --max-usd / N), then merged in dataset order. Processes, not asyncio tasks: run_runtime_case swaps
module-level hooks per case, so cases must not share one process concurrently. Latency under N > 1 includes
contention; use --workers 1 for latency numbers.

Profiles (--profile NAME, catalog/eval_profiles.yaml via eval/profiles.py): the flags a run is measured with are
declared, not taken from whatever .env holds (2026-12-15: smoke @4e501b3 ran with RAG off from .env and N82/N54
"regressed" — same prompts byte for byte once the flags matched). The profile is written into os.environ before any
flag is read (beats .env; --workers children get it too) and checked; a mismatch stops the run. Live defaults to
`baseline`; echo runs with the process config unless --profile is given. Ablation = another profile (`rag_off`,
`mini_only`); colours compare only between runs of the same profile. The report records "profile".

Few-shot misses: with PLANNER_RAG_EXAMPLES on, a slow embedding (over planner._RAG_EXAMPLES_TIMEOUT_SECONDS) silently falls back to the base prompt.
Each repeat records few_shot_missed (Planner prompts built without examples); summary.few_shot_missed totals them,
so a noisy run can be told apart from a real regression. knowledge_missed does the same for the business-context
lookup (timeout / error, not "nothing relevant"): that prompt differs, so a replay reports a miss for it.

Latency: wall time of each repeat (whole API path: guards, Planner, cascade, verifier); summary.latency_s has
p50 / p95 / max over all repeats (nearest rank).
"""

import argparse
import asyncio
import atexit
import json
import logging
import math
import os
import subprocess
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # gốc repo: chạy được không cần PYTHONPATH

os.environ.setdefault("LLM_DAILY_CAP", "100000")

from langchain_core.callbacks import get_usage_metadata_callback  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402
from langchain_core.runnables import RunnableLambda  # noqa: E402

from eval.fingerprint import config_diff_lines, fingerprint  # noqa: E402
from eval.planner_runtime import run_runtime_case  # noqa: E402
from eval.profiles import ProfileError, apply_profile  # noqa: E402
from eval.run_ticket_semantics import load_cases, plan_snapshot  # noqa: E402
from src.agents.agentic_rag.planner_context import LOOKUP_FAILURES, RetrievalScope  # noqa: E402
from src.agents.query_registry import DOMAIN_REGISTRY  # noqa: E402
from src.flags import flag  # noqa: E402
from src.services import llm_cache  # noqa: E402
from src.services.llm_cost import usage_usd  # noqa: E402
from src.services.tracing import setup_tracing, shutdown_tracing  # noqa: E402

# One price table for eval and the app's daily spend alert: src/services/llm_cost.py.


def usage_cost(usage_by_model):
    """{model: usage_metadata} -> {model: {in, cached_in, out, usd}} plus a 'total' row (usd None if unpriced)."""
    rows, total = {}, {"in": 0, "cached_in": 0, "out": 0, "usd": 0.0}
    for model, u in usage_by_model.items():
        inp, out = u.get("input_tokens", 0), u.get("output_tokens", 0)
        cached = (u.get("input_token_details") or {}).get("cache_read", 0) or 0
        usd = usage_usd(model, u)
        rows[model] = {"in": inp, "cached_in": cached, "out": out, "usd": usd}
        for k in ("in", "cached_in", "out"):
            total[k] += rows[model][k]
        total["usd"] = None if usd is None or total["usd"] is None else total["usd"] + usd
    rows["total"] = total
    return rows


def add_cost(acc, cost):
    for model, row in cost.items():
        cur = acc.setdefault(model, {"in": 0, "cached_in": 0, "out": 0, "usd": 0.0})
        for k in ("in", "cached_in", "out"):
            cur[k] += row[k]
        cur["usd"] = None if row["usd"] is None or cur["usd"] is None else cur["usd"] + row["usd"]


def percentile(values, q):
    """Nearest-rank percentile (q in 0..100) of a non-empty list; None if empty."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q / 100 * len(ordered)) - 1)]


def latency_summary(seconds):
    """{p50, p95, max, n} in seconds (3 decimals), or None when nothing ran."""
    if not seconds:
        return None
    return {"p50": round(percentile(seconds, 50), 3), "p95": round(percentile(seconds, 95), 3),
            "max": round(max(seconds), 3), "n": len(seconds)}


def budget_stop(run_cost, max_usd):
    """Reason to stop before the next case, or None. Unknown cost (unpriced model) stops too: fail safe."""
    if not max_usd or not run_cost:
        return None
    spent = run_cost.get("total", {}).get("usd")
    if spent is None:
        return "unpriced_model"
    return f"max_usd {max_usd} reached (${spent:.4f})" if spent >= max_usd else None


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
    lookup = (trace.get("retrieval") or {}).get("fallback_reason")
    got = planner.analysis.model_dump(mode="json", exclude={"suggestions"}) if planner else None
    return {
        "pass": bool(ok), "kind": kind, "status": status, "http": trace.get("http_status"),
        "chips": error.get("suggestions"), "message": error.get("message"), "proposal": proposal is not None,
        "plan_match": plan == exp_plan if exp_plan else None,
        "proposal_match": pplan == exp_plan if (exp_plan and pplan) else None,
        "planner_analysis": got, "errors": [type(e).__name__ + ":" + str(e)[:200] for e in trace.get("errors", [])],
        "knowledge_missed": lookup if lookup in LOOKUP_FAILURES else None,
    }


def select_cases(args):
    cases = load_cases(Path(args.dataset))
    if args.only:
        keep = set(args.only.split(","))
        cases = [c for c in cases if c["source_id"] in keep or c["id"] in keep]
    return cases


async def run(args):
    cases = select_cases(args)
    if getattr(args, "workers", 1) > 1 and len(cases) > 1:
        summary = run_sharded(args, cases)
    else:
        rows, run_cost, latencies, stopped = await run_cases(args, cases)
        summary = write_report(args, rows, run_cost, latencies, stopped, len(cases))
    return summary


def resolve_profile(mode, profile):
    """Profile to apply: the one given, else ``baseline`` for live (comparable colours), else None for echo."""
    return profile or ("baseline" if mode == "live" else None)


_few_shot_missed = [0]


def count_few_shot_misses() -> None:
    """Wrap the Planner prompt builder: count prompts built without few-shot while PLANNER_RAG_EXAMPLES is on."""
    from src.agents import planner

    if getattr(planner._system_prompt, "_counts_misses", False):
        return
    inner = planner._system_prompt

    async def wrapped(*args, **kwargs):
        prompt = await inner(*args, **kwargs)
        if flag("rag_examples") and planner._RAG_HEADING not in prompt:
            _few_shot_missed[0] += 1
        return prompt

    wrapped._counts_misses = True
    planner._system_prompt = wrapped


async def run_cases(args, cases):
    """Run ``cases`` serially in this process -> (rows, run_cost, latencies, stop_reason)."""
    scope = RetrievalScope("manager", DOMAIN_REGISTRY)
    rows, run_cost, latencies, stopped = [], {}, [], None
    max_usd = args.max_usd if args.mode == "live" else 0
    if args.mode == "live":  # embed the example bank once per process, before the first case's clock starts
        from src.agents.planner import warm_example_bank

        await warm_example_bank()
    for case in cases:
        stopped = budget_stop(run_cost, max_usd)
        if stopped:
            print(f"STOP before {case['source_id']}: {stopped}", flush=True)
            break
        reps = []
        for repeat in range(args.repeats):
            llm = echo_llm(case) if args.mode == "echo" else None
            started, missed_before = time.perf_counter(), _few_shot_missed[0]
            cache_before = dict(llm_cache.STATS)
            slot = llm_cache.CACHE_SLOT.set(repeat)  # repeat N replays sample N: FLAKY stays FLAKY on replay
            with get_usage_metadata_callback() as usage:
                try:
                    trace = await run_runtime_case(case["ticket"], llm=llm, knowledge_scope=scope)
                    rep = outcome(case, trace)
                except Exception as exc:  # keep going; a crash is a fail
                    rep = {"pass": False, "kind": "crash", "errors": [f"{type(exc).__name__}:{exc}"[:300]]}
                finally:
                    llm_cache.CACHE_SLOT.reset(slot)
            if flag("llm_cache"):
                rep["llm_cache"] = {k: llm_cache.STATS[k] - cache_before.get(k, 0) for k in ("hit", "miss", "write")}
            rep["latency_s"] = round(time.perf_counter() - started, 3)
            rep["few_shot_missed"] = _few_shot_missed[0] - missed_before
            latencies.append(rep["latency_s"])
            rep["cost"] = usage_cost(usage.usage_metadata)
            add_cost(run_cost, rep["cost"])
            reps.append(rep)
        passes = sum(r["pass"] for r in reps)
        verdict = "PASS" if passes == len(reps) else ("FLAKY" if passes else "FAIL")
        case_usd = sum(r["cost"]["total"]["usd"] or 0 for r in reps)
        rows.append({"id": case["id"], "source_id": case["source_id"], "group": case["category"],
                     "style": case.get("style"), "question": case["ticket"]["question"],
                     "expected": case["expected_status"], "verdict": verdict, "usd": case_usd, "repeats": reps})
        if not args.quiet or verdict != "PASS":
            print(f"{case['source_id']:>5} {verdict:5} exp={case['expected_status']:<19} got={[r['kind'] for r in reps]}"
                  f" ${case_usd:.5f}", flush=True)
    return rows, run_cost, latencies, stopped


def _spawn(cmd):
    return subprocess.Popen(cmd)


def run_sharded(args, cases):
    """Split ``cases`` over child processes (see module docstring), merge their reports in dataset order."""
    workers = min(args.workers, len(cases))
    shards = [cases[i::workers] for i in range(workers)]
    out_dir = Path(args.output).parent / (Path(args.output).stem + ".shards")
    out_dir.mkdir(parents=True, exist_ok=True)
    procs = []
    for i, shard in enumerate(shards):
        cmd = [sys.executable, str(Path(__file__).resolve()), "run", "--dataset", args.dataset, "--mode", args.mode,
               "--repeats", str(args.repeats), "--only", ",".join(c["id"] for c in shard), "--workers", "1",
               "--max-usd", str(args.max_usd / workers), "--output", str(out_dir / f"shard{i}.json"), "--quiet"]
        if getattr(args, "profile", None):
            cmd += ["--profile", args.profile]
        if getattr(args, "llm_cache", "off") != "off":
            cmd += ["--llm-cache", args.llm_cache]
        procs.append(_spawn(cmd))
    codes = [proc.wait() for proc in procs]
    if any(codes):
        sys.exit(f"worker exit codes {codes}; shard reports in {out_dir}")
    by_id, run_cost, stops = {}, {}, []
    for i in range(workers):
        report = json.loads((out_dir / f"shard{i}.json").read_text(encoding="utf-8"))
        by_id.update({row["id"]: row for row in report["cases"]})
        for model, row in report["summary"]["cost"]["by_model"].items():
            if model != "total":
                add_cost(run_cost, {model: row})
        add_cost(run_cost, {"total": report["summary"]["cost"]["by_model"].get("total", {
            "in": 0, "cached_in": 0, "out": 0, "usd": 0.0})})
        if report["summary"].get("stopped_early"):
            stops.append(f"shard{i}: {report['summary']['stopped_early']['reason']}")
    rows = [by_id[c["id"]] for c in cases if c["id"] in by_id]
    latencies = [rep["latency_s"] for row in rows for rep in row["repeats"]]
    for f in out_dir.glob("shard*.json"):
        f.unlink()
    out_dir.rmdir()
    return write_report(args, rows, run_cost, latencies, "; ".join(stops) or None, len(cases))


def write_report(args, rows, run_cost, latencies, stopped, total_cases):
    rev = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False).stdout.strip()
    calls = len(rows) * args.repeats
    total_usd = run_cost.get("total", {}).get("usd")
    summary = {
        "verdicts": dict(Counter(r["verdict"] for r in rows)),
        "cost": {"by_model": run_cost, "usd_total": total_usd, "runs": calls,
                 "usd_per_run": (total_usd / calls) if (total_usd is not None and calls) else None},
        "by_group": {g: dict(Counter(r["verdict"] for r in rows if r["group"] == g))
                     for g in sorted({r["group"] for r in rows})},
        "latency_s": latency_summary(latencies),
        "stopped_early": {"reason": stopped, "cases_done": len(rows), "cases_total": total_cases} if stopped else None,
        "workers": getattr(args, "workers", 1),
        "few_shot_missed": sum(rep.get("few_shot_missed", 0) for r in rows for rep in r["repeats"]),
        "knowledge_missed": sum(bool(rep.get("knowledge_missed")) for r in rows for rep in r["repeats"]),
        "llm_cache": cache_summary(rows) if flag("llm_cache") else None,
    }
    report = {"profile": getattr(args, "profile", None), "mode": args.mode, "repeats": args.repeats, "code_revision": rev, "dataset": args.dataset,
              "generated_at": datetime.now(UTC).isoformat(),
              "rag": {"PLANNER_RAG_ENABLED": "1" if flag("rag_enabled") else "0",
                      "PLANNER_RAG_EXAMPLES": "1" if flag("rag_examples") else "0"},
              "cascade_model": (flag("cascade_model") or None)
              if args.mode == "live" else None,
              "fingerprint": fingerprint(args.dataset),
              "summary": summary, "cases": rows}
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    if args.quiet:
        usd, lat = summary["cost"]["usd_per_run"], summary["latency_s"] or {}
        print(f"verdicts={summary['verdicts']} runs={calls} usd_total={total_usd or 0:.4f}"
              f" usd_per_run={usd or 0:.5f} p50={lat.get('p50')}s p95={lat.get('p95')}s"
              f"{' few_shot_missed=' + str(summary['few_shot_missed']) if summary['few_shot_missed'] else ''}"
              f"{' knowledge_missed=' + str(summary['knowledge_missed']) if summary['knowledge_missed'] else ''}"
              f"{' llm_cache=' + json.dumps(summary['llm_cache']) if summary['llm_cache'] else ''}"
              f"{' STOPPED_EARLY' if stopped else ''} -> {args.output}")
    else:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
    return summary


def cache_summary(rows):
    """{mode, hit, miss, write} over every repeat; ``faithful`` is False when a replay had to refuse a prompt."""
    total = Counter()
    for row in rows:
        for rep in row["repeats"]:
            total.update(rep.get("llm_cache") or {})
    mode = str(flag("llm_cache"))
    out = {"mode": mode, **{k: total[k] for k in ("hit", "miss", "write")}}
    if mode == "replay":
        out["faithful"] = total["miss"] == 0
    return out


def strict_failure(summary):
    """--strict: message if any case is not PASS, the run stopped early or a replay missed a recording, else None."""
    bad = {k: v for k, v in summary["verdicts"].items() if k != "PASS"}
    if summary.get("stopped_early"):
        bad["stopped_early"] = summary["stopped_early"]["reason"]
    if (summary.get("llm_cache") or {}).get("faithful") is False:
        bad["replay_misses"] = summary["llm_cache"]["miss"]
        if summary.get("knowledge_missed"):  # why the prompts differ: the lookup was skipped, the code did not change them
            bad["knowledge_missed"] = summary["knowledge_missed"]
    return f"--strict: not all PASS {bad}" if bad else None


def compare(args):
    """Colors file: {source_id: green|yellow|red}, assigned on the baseline. New verdict PASS -> green."""
    colors = yaml.safe_load(Path(args.colors).read_text(encoding="utf-8"))
    new_report = json.loads(Path(args.new).read_text(encoding="utf-8"))
    new = {r["source_id"]: r["verdict"] for r in new_report["cases"]}
    moves = Counter()
    regress, gained = [], []
    if len(new) < len(colors):
        print(f"subset: comparing {len(new)}/{len(colors)} cases present in --new")
    for sid, color in colors.items():
        if sid not in new:
            continue
        now = "green" if new.get(sid) == "PASS" else "not_green"
        moves[(color, now)] += 1
        if color == "green" and now != "green":
            regress.append(sid)
        if color != "green" and now == "green":
            gained.append(f"{sid}({color})")
    print("transitions:", {f"{a}->{b}": n for (a, b), n in sorted(moves.items())})
    print("❌ GREEN REGRESSIONS:", regress or "none")
    print("✅ newly green:", gained or "none")
    if args.baseline:  # config diff right above the VERDICT: a drifted run must be impossible to miss
        base_report = json.loads(Path(args.baseline).read_text(encoding="utf-8"))
        print("\n".join(config_diff_lines(base_report, new_report)))
    print("VERDICT:", "FAIL (green regressed)" if regress else ("SUCCESS" if gained else "NO GAIN"))
    for label, path in (("baseline", args.baseline), ("new", args.new)):
        summary = json.loads(Path(path).read_text(encoding="utf-8"))["summary"] if path else {}
        cost, lat = summary.get("cost"), summary.get("latency_s")
        if cost and cost.get("usd_per_run") is not None:
            print(f"$ {label}: total ${cost['usd_total']:.4f} · ${cost['usd_per_run']:.5f}/câu-lượt ({cost['runs']} lượt)")
        if lat:
            print(f"⏱ {label}: p50 {lat['p50']}s · p95 {lat['p95']}s · max {lat['max']}s ({lat['n']} lượt)")
        if summary.get("few_shot_missed"):
            print(f"⚠️ {label}: few-shot missed in {summary['few_shot_missed']} Planner prompt(s) (embedding over the few-shot budget)")
        if summary.get("knowledge_missed"):
            print(f"⚠️ {label}: business context missed in {summary['knowledge_missed']} run(s) (lookup too slow or broken): "
                  "prompts differ from the recording, not a regression")
        if summary.get("stopped_early"):
            print(f"⚠️ {label}: STOPPED EARLY {summary['stopped_early']}")
        if cache := summary.get("llm_cache"):
            note = " ⚠️ NOT a faithful replay: prompts changed since recording" if cache.get("faithful") is False else ""
            print(f"🎞️ {label}: llm_cache {cache['mode']} hit {cache['hit']} · miss {cache['miss']}{note}")


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--dataset", required=True)
    r.add_argument("--mode", choices=["echo", "live"], default="echo")
    r.add_argument("--repeats", type=int, default=2)
    r.add_argument("--only")
    r.add_argument("--output", required=True)
    r.add_argument("--strict", action="store_true", help="exit 1 unless every case PASSes (CI gate for echo runs)")
    r.add_argument("--workers", type=int, default=1,
                   help="split cases over N child processes (faster; latency numbers include contention)")
    r.add_argument("--max-usd", type=float, default=1.0,
                   help="live only: stop before the next case once the run has spent this much (0 = no cap)")
    r.add_argument("--quiet", action="store_true",
                   help="print only non-PASS cases + a one-line summary; mute app logs (full detail stays in --output)")
    r.add_argument("--llm-cache", choices=["off", "readwrite", "replay"], default="off",
                   help="live only: readwrite = pay only for prompts not recorded yet; replay = $0, unrecorded prompt"
                        " → error (src/services/llm_cache.py, recordings in eval/.llm_cache)")
    r.add_argument("--profile",
                   help="flag profile from catalog/eval_profiles.yaml (beats .env); default: baseline for live, none for echo")
    c = sub.add_parser("compare")
    c.add_argument("--baseline")
    c.add_argument("--colors", required=True)
    c.add_argument("--new", required=True)
    args = p.parse_args()
    if args.cmd == "run":
        args.profile = resolve_profile(args.mode, args.profile)
        if args.profile:
            try:
                apply_profile(args.profile)  # trước mọi lần đọc cờ; process con (--workers) thừa kế env + nhận --profile
            except ProfileError as exc:
                sys.exit(f"eval profile: {exc}")
        if args.llm_cache != "off":
            if args.mode != "live":
                sys.exit("--llm-cache needs --mode live (echo never calls the network)")
            os.environ["LLM_CACHE"] = args.llm_cache  # sau profile: ghi/phát lại không đổi hành vi, chỉ đổi nguồn câu trả lời
            os.environ.setdefault("LLM_CACHE_DIR", str(Path(__file__).resolve().parents[1] / ".llm_cache"))
        if args.mode == "live":
            # Cache embedding trên đĩa (không đổi hành vi, nên không nằm trong profile): 4 worker dùng chung, lần chạy sau ấm sẵn.
            os.environ.setdefault("PLANNER_RAG_EMBED_CACHE_DIR", str(Path(__file__).resolve().parents[1] / ".embed_cache"))
        if args.mode == "echo":
            # Echo = $0 + deterministic: the LLM is a fixture, so few-shot text cannot change the result, but its
            # embedding call is the one paid network call left (key from .env). Pinned off; fingerprint shows it.
            os.environ["PLANNER_RAG_EXAMPLES"] = "0"
        # TRACING_ENABLED=1 → mỗi câu eval là 1 cây trace trên Phoenix (xem vì sao FAIL không cần gọi lại API).
        setup_tracing()
        atexit.register(shutdown_tracing)
        if args.quiet:
            logging.disable(logging.WARNING)
        from src.config import get_settings, llm_api_key
        if args.mode == "live" and args.llm_cache != "replay" and not (os.getenv("OPENAI_API_KEY") or llm_api_key(get_settings())):
            sys.exit("live mode needs OPENAI_API_KEY")
        count_few_shot_misses()
        if args.mode == "echo":
            os.environ.pop("OPENAI_API_KEY", None)
            # Gate câu nhảm tự tạo LLM và đọc key từ .env: echo thay bằng fixture "data_request" (lexicon vẫn chạy), $0.
            from src.agents.planner_guards import junk_input
            junk_input._agent_llm = lambda: RunnableLambda(lambda _: AIMessage(content="data_request"))
        summary = asyncio.run(run(args))
        if args.strict and (failure := strict_failure(summary)):
            sys.exit(failure)
    else:
        compare(args)


if __name__ == "__main__":
    main()
