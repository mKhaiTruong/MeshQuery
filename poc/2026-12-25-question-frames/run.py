"""POC: cùng khung câu, đổi tháng thì LLM có hiểu y như cũ không? (issue #4)

    python poc/2026-12-25-question-frames/run.py --llm-cache readwrite --max-usd 0.10
    python poc/2026-12-25-question-frames/run.py --llm-cache replay

1. 10 khung × 4 tháng qua đúng POST /tickets với LLM thật; giữ câu trả lời thô của Planner.
2. $0: đưa câu trả lời của tháng A cho tháng B, chạy lại guard + kiểm plan + plan builder, so với LLM hỏi thẳng tháng B.
"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE, ROOT = Path(__file__).resolve().parent, Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "eval" / "ar12")]
AR12, HO1, LADDER = "eval/ar12/planner_unseen_v2.yaml", "eval/ho1/ho1_v1.yaml", "eval/human_ladder/ladder_v1.yaml"
MONTHS = (8, 9, 10, 11)
# (tên, bộ, câu trong bộ, khung). Câu trong bộ phải đúng bằng khung điền tháng của nó: build() kiểm.
FRAMES = [
    ("issue", None, None, "doanh thu quy gán tháng {m}/2026"),
    ("K02", HO1, 11, "tôi muốn check roas đối sát của email t{m} năm nay"),
    ("K77", HO1, 10, "FB vs EMail, à thôi bo 3 email đi, tôi cần mỗi cái kia thôi. đưa chi phí t{m}.2026 nhé."),
    ("Q25", LADDER, 10, "doanh thu thuần ghi công tuyến tính theo camp t{m}/2026"),
    ("N18", AR12, 10, "top 5 chiến dịch ROAS báo cáo cao nhất t{m}/2026, bỏ fb"),
    ("K36", HO1, 10, "roas ds < 1 t{m} năm nay"),
    ("N22", AR12, 8, "Tìm các campaign trên Google có cp qc > 15tr ở tháng {m}/2026."),
    ("K04", HO1, 10, "compare 2 loại roas của fb vào t{m}.2026"),
    ("N47", AR12, 8, "Cho tôi xem ROAS của tất cả các chiến dịch trong tháng {m}/2026."),
    ("Q16", LADDER, 9, "Giá trị trung bình mỗi đơn hàng hoàn tất trong tháng {m} năm 2026 là bao nhiêu?"),
]


def no_period(value, month):
    """Bỏ kỳ khỏi plan: ngày đầu / cuối tháng và nhãn tháng thành chữ giữ chỗ."""
    text = json.dumps(value, sort_keys=True, ensure_ascii=False)
    for date, name in ((f"2026-{month:02}-01", "<đầu>"), (f"2026-{month + 1:02}-01", "<cuối>"), (f"2026-{month:02}", "<tháng>")):
        text = text.replace(date, name)
    return text


def build():
    from act_eval import load_cases

    sets = {path: load_cases(ROOT / path) for path in (AR12, HO1, LADDER)}
    for name, path, month, frame in FRAMES:
        if path is None:
            yield name, frame, "ready", None
            continue
        case = next(c for c in sets[path] if c["ticket"]["question"] == frame.format(m=month))
        plan = case["expected_plan"]
        yield name, frame, case["expected_status"], no_period(plan, month) if plan else None


async def ask(question, month, llm=None):
    """1 câu qua POST /tickets → {status, shape (plan bỏ kỳ), raw (câu trả lời Planner được nhận), calls}."""
    from eval.planner_runtime import run_runtime_case
    from eval.run_ticket_semantics import plan_snapshot
    from src.agents.agentic_rag.planner_context import RetrievalScope
    from src.agents.query_registry import DOMAIN_REGISTRY

    trace = await run_runtime_case({"question": question}, llm=llm, knowledge_scope=RetrievalScope("manager", DOMAIN_REGISTRY))
    built, response = trace["builder_result"], trace["response"]
    plan = plan_snapshot(built.plan, built.bindings) if built is not None and built.plan is not None else None
    answers = [c for c in trace["calls"] if c["stage"] == "classifier" and "error" not in c and c["responses"]]
    return {
        "status": response["ticket"]["status"] if "ticket" in response else f"http_{trace['http_status']}",
        "shape": no_period(plan, month) if plan else None,
        "raw": answers[-1]["responses"][-1]["raw"] if answers else None,
        "models": [c.get("provider", {}).get("model") for c in trace["calls"]],
        "chips": (response.get("error") or {}).get("suggestions"),
        "errors": [f"{type(e).__name__}:{e}"[:200] for e in trace["errors"]],
    }


async def reuse(raw, question, month):
    """Câu trả lời thô của tháng khác cho câu này: LLM giả trả `raw`, verifier coi như đã khớp từ lần ghi."""
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    calls = []

    def respond(_):
        calls.append(1)
        metric = (json.loads(raw).get("metrics") or ["ad_spend"])[0]
        return AIMessage(content=raw if len(calls) == 1 else json.dumps({"verdict": "match", "metric": metric, "quote": ""}))

    return await ask(question, month, RunnableLambda(respond))


async def main(args):
    from act_eval import usage_cost
    from langchain_core.callbacks import get_usage_metadata_callback
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda

    from src.agents.planner import warm_example_bank
    from src.agents.planner_guards import junk_input
    from src.services import llm_cache

    await warm_example_bank()
    frames, spent, dearest = [], 0.0, 0.004
    for name, frame, want, label in build():
        rows = {}
        for month in MONTHS:
            if spent + dearest > args.max_usd:
                sys.exit(f"DỪNG trước {name} T{month}: đã tốn ${spent:.4f}, câu nữa có thể vượt ${args.max_usd}")
            started = time.perf_counter()
            with get_usage_metadata_callback() as usage:
                row = await ask(frame.format(m=month), month)
            usd = usage_cost(usage.usage_metadata)["total"]["usd"]
            if usd is None:
                sys.exit(f"DỪNG: không biết giá model {list(usage.usage_metadata)}")
            spent, dearest = spent + usd, max(dearest, usd)
            rows[month] = {**row, "usd": usd, "seconds": round(time.perf_counter() - started, 2)}
        frames.append({"name": name, "frame": frame, "want": want, "label": label, "months": rows})
        print(f"{name:<6} {[rows[m]['status'] for m in MONTHS]} khác nhau: {len({(r['status'], r['shape']) for r in rows.values()})} kiểu  ${spent:.4f}", flush=True)

    # Từ đây $0: không lời gọi nào ra ngoài.
    os.environ["PLANNER_RAG_EXAMPLES"] = "0"
    junk_input._agent_llm = lambda: RunnableLambda(lambda _: AIMessage(content="data_request"))
    for f in frames:
        f["label"] = f["label"] or (f["months"][10]["shape"] if f["name"] == "issue" else None)  # câu của Khuê: đọc tận mắt
        ready = {m: r for m, r in f["months"].items() if r["shape"]}
        f["drift"] = bool(ready) and len({(r["status"], r["shape"]) for r in f["months"].values()}) > 1
        f["two_plans"] = len({r["shape"] for r in ready.values()}) > 1
        f["pairs"] = []
        for source, row in ready.items():
            for month in MONTHS:
                if month == source:
                    continue
                got, live = await reuse(row["raw"], f["frame"].format(m=month), month), f["months"][month]
                f["pairs"].append({
                    "from": source, "to": month, "same_as_live": got["shape"] == live["shape"] and got["status"] == live["status"],
                    "right": got["shape"] == f["label"], "live_right": live["shape"] == f["label"], "status": got["status"], "errors": got["errors"],
                })
    pairs = [p for f in frames for p in f["pairs"]]
    live = [r for f in frames for r in f["months"].values()]
    asked = [(f, r) for f in frames for r in f["months"].values()]
    summary = {
        "questions": len(live), "usd": round(spent, 5), "seconds_avg": round(sum(r["seconds"] for r in live) / len(live), 2),
        "ready_frames": sum(any(r["shape"] for r in f["months"].values()) for f in frames),
        "drift_frames": [f["name"] for f in frames if f["drift"]], "two_plan_frames": [f["name"] for f in frames if f["two_plans"]],
        "live_right": sum((r["shape"] == f["label"]) if f["want"] == "ready" else r["status"] == f["want"] for f, r in asked),
        "pairs": len(pairs), "pairs_same_as_live": sum(p["same_as_live"] for p in pairs), "pairs_right": sum(p["right"] for p in pairs),
        "pairs_broken_by_reuse": sum(p["live_right"] and not p["right"] for p in pairs), "llm_cache": dict(llm_cache.STATS),
    }
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    out = HERE / ("results.json" if args.llm_cache == "readwrite" else "results_replay.json")
    out.write_text(json.dumps({"commit": commit, "args": vars(args), "summary": summary, "frames": frames}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1), "→", out.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--llm-cache", choices=["readwrite", "replay"], required=True)
    parser.add_argument("--max-usd", type=float, default=0.10)
    arguments = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    from eval.profiles import apply_profile

    apply_profile("baseline")
    os.environ.update(LLM_CACHE=arguments.llm_cache, LLM_CACHE_DIR=str(ROOT / "eval/.llm_cache"), LLM_DAILY_CAP="1000", LANGCHAIN_TRACING_V2="false",
                      PLANNER_RAG_EMBED_CACHE_DIR=str(ROOT / "eval/.embed_cache"))
    import logging

    logging.disable(logging.WARNING)
    asyncio.run(main(arguments))
