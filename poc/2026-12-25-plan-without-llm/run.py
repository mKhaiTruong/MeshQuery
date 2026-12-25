"""POC: code tự lập plan câu đơn giản. $0, tự chặn mạng.

    python poc/2026-12-25-plan-without-llm/run.py [--workers 6]

Mỗi câu đi qua đúng luồng POST /tickets (chuẩn hoá → guard → "LLM" → kiểm plan → plan builder); "LLM" ở đây là code_plan.
Code nhường → dừng câu đó, đếm là "cần LLM". Ghi results.json cạnh file này.
"""

import argparse
import asyncio
import json
import logging
import os
import socket
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE, ROOT = Path(__file__).resolve().parent, Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "eval" / "ar12"), str(HERE)]
SETS = {"AR12 (dev)": "eval/ar12/planner_unseen_v2.yaml", "HO1": "eval/ho1/ho1_v1.yaml", "ladder": "eval/human_ladder/ladder_v1.yaml",
        "VTDD": "eval/viettat_vs_daydu/vtdd_v1.yaml", "biến thể": "eval/variants/variants_v1.yaml"}


def setup():
    os.environ.update(PLANNER_RAG_EXAMPLES="0", OPENAI_API_KEY="", LANGCHAIN_TRACING_V2="false", LLM_CACHE="")
    real = socket.getaddrinfo

    def local_only(host, *args, **kwargs):
        if host not in ("127.0.0.1", "localhost", "::1", None):
            raise OSError(f"POC: mạng bị chặn ({host})")
        return real(host, *args, **kwargs)

    socket.getaddrinfo = local_only
    logging.disable(logging.CRITICAL)
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    from src.agents.planner_guards import junk_input
    junk_input._agent_llm = lambda: RunnableLambda(lambda _: AIMessage(content="data_request"))


async def ask(case):
    """Chạy 1 câu → {who: guard / llm / code, why, question đã chuẩn hoá, outcome}."""
    from act_eval import outcome
    from code_plan import code_plan
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    from eval.planner_runtime import run_runtime_case
    from src.agents.agentic_rag.planner_context import RetrievalScope
    from src.agents.query_registry import DOMAIN_REGISTRY

    seen = {"who": "guard", "why": "", "read": ""}

    def respond(messages):
        if seen["who"] == "code":  # lượt 2 = verifier hỏi "đúng chỉ số chưa": nhánh này không gọi LLM nên coi như khớp
            return AIMessage(content=json.dumps({"verdict": "match", "metric": seen["metric"], "quote": seen["read"]}))
        payload = json.loads(messages[-1].content)
        seen["read"] = (payload.get("ticket") or payload)["question"]
        plan, seen["why"] = code_plan(seen["read"], channels=True)
        if plan is None:
            seen["who"] = "llm"
            raise RuntimeError("nhường LLM")
        seen.update(who="code", metric=plan["metrics"][0])
        return AIMessage(content=json.dumps(plan))

    trace = await run_runtime_case(case["ticket"], llm=RunnableLambda(respond), knowledge_scope=RetrievalScope("manager", DOMAIN_REGISTRY))
    result = outcome(case, trace)
    if seen["who"] == "code" and result["status"] != "awaiting_plan_approval":
        seen.update(who="llm", why=f"validator không nhận: {result['status']}")  # tích hợp thật cũng nhường ở đây
    filters = (result["planner_analysis"] or {}).get("filters") or {}
    built = trace["builder_result"].plan if seen["who"] == "code" else None
    math = next((o.args["adjustment"] for o in built.operations if o.args.get("adjustment")), None) if built else None
    return {**seen, "amount": (str(math["op"]), str(math["amount"])) if math else None, "pass": result["pass"], "analysis": result["planner_analysis"], "channels": bool(filters.get("channels") or filters.get("exclude_channels"))}


def work(cases):
    async def go():
        return [{**{k: c[k] for k in ("set", "id", "q", "want")}, **await ask(c["case"])} for c in cases]
    return asyncio.run(go())


def build():
    from act_eval import load_cases
    from cases import grid, traps

    from src.agents.planner_patterns import _strip_accents

    def fake(question):
        return {"ticket": {"question": question}, "expected_status": "ready", "expected_plan": {}, "expected_analysis": {}}

    for name, path in SETS.items():
        for c in load_cases(ROOT / path):
            a = c["expected_analysis"]
            simple = c["expected_status"] == "ready" and a.get("intent") == "query_metric"
            yield {"set": name, "id": c["source_id"], "q": c["ticket"]["question"], "case": c,
                   "want": {"status": c["expected_status"], "simple": simple, "from_dev": "AR12" in c["id"] and name != "AR12 (dev)"}}
    for i, (q, want) in enumerate(grid()):
        for tag, text in (("", q), ("-kd", _strip_accents(q))):
            yield {"set": "lưới", "id": f"G{i}{tag}", "q": text, "want": want, "case": fake(text)}
    for i, (q, extra, metric, need) in enumerate(traps()):
        for tag, text in (("", q), ("-kd", _strip_accents(q))):
            yield {"set": "bẫy", "id": f"T{i}{tag}", "q": text, "want": {"extra": extra, "metric": metric, "need": need}, "case": fake(text)}


def judge(row):
    """right / wrong khi code trả plan; None khi guard hoặc LLM lo."""
    if row["who"] != "code":
        return None
    got, want = row["analysis"], row["want"]
    if row["set"] == "lưới":
        ok = got["metrics"] == [want["metric"]] and got["filters"]["period_start"] == want["start"] and not row["channels"]
    elif row["set"] == "bẫy":
        need = want["need"]
        ok = need is not None and got["metrics"] == [want["metric"]] and all(
            (sorted(got["filters"][k]) if got["filters"][k] else None) == need.get(k) for k in ("channels", "exclude_channels")
        ) and row["amount"] == need.get("amount")
    else:
        ok = row["pass"] and want["status"] == "ready"
    return "right" if ok else "wrong"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=10)
    args = parser.parse_args()
    started = time.time()
    setup()
    cases = list(build())
    with ProcessPoolExecutor(args.workers, initializer=setup) as pool:
        rows = [r for part in pool.map(work, [cases[i::args.workers * 4] for i in range(args.workers * 4)]) for r in part]
    for r in rows:
        r["verdict"] = judge(r)
    summary = {}
    print(f"{'bộ':<12}{'câu':>6}{'guard':>7}{'LLM':>6}{'code':>6}{'sai':>5}   độ phủ câu đơn giản: A / B")
    for name in [*SETS, "lưới", "bẫy"]:
        part = [r for r in rows if r["set"] == name]
        who = Counter(r["who"] for r in part)
        simple = part if name == "lưới" else [r for r in part if r["want"].get("simple")]
        cover = {b: sum(r["verdict"] == "right" and (b == "B" or not r["channels"]) for r in simple) for b in "AB"}
        wrong = [r for r in part if r["verdict"] == "wrong"]
        summary[name] = {"n": len(part), **who, "wrong_A": sum(not r["channels"] for r in wrong), "wrong_B": len(wrong), "simple": len(simple), "cover": cover}
        print(f"{name:<12}{len(part):>6}{who['guard']:>7}{who['llm']:>6}{who['code']:>6}{len(wrong):>5}   {cover['A']} / {cover['B']} trên {len(simple)}")
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    keep = ("set", "id", "q", "read", "who", "why", "verdict", "channels", "want")
    (HERE / "results.json").write_text(json.dumps({"commit": commit, "seconds": round(time.time() - started), "usd": 0, "summary": summary,
        "rows": [{k: r.get(k) for k in keep} for r in rows
                  if (r["set"] in SETS and (r["who"] == "code" or r["want"].get("simple"))) or (r["set"] not in SETS and (r["verdict"] == "wrong" or r["set"] == "lưới" and r["verdict"] != "right"))]},
        ensure_ascii=False, indent=1), encoding="utf-8")
    for r in [r for r in rows if r["verdict"] == "wrong"][:40]:
        print("SAI", r["set"], r["id"], repr(r["q"]), "→ đọc:", repr(r["read"]), r["analysis"]["metrics"], r["analysis"]["filters"]["period_start"])
    print(f"{time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
