"""Quét rộng $0: bộ nhớ khung câu trên mọi câu `ready` có đáp án (5 bộ eval), hỏi sang các tháng khác.

    python poc/2026-12-25-question-frames/check_memory.py --workers 8

Mỗi câu: LLM giả trả đúng đáp án ở tháng gốc → app nhớ khung → hỏi các tháng 08–11/2026 còn lại. Từ lúc đó LLM giả báo lỗi nếu bị gọi.
Đạt khi mọi plan nhận được = đáp án gốc, chỉ khác tháng.
"""

import argparse
import asyncio
import json
import logging
import os
import re
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

HERE, ROOT = Path(__file__).resolve().parent, Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "eval" / "ar12"), str(HERE)]
SETS = {"AR12": "eval/ar12/planner_unseen_v2.yaml", "HO1": "eval/ho1/ho1_v1.yaml", "ladder": "eval/human_ladder/ladder_v1.yaml",
        "VTDD": "eval/viettat_vs_daydu/vtdd_v1.yaml", "biến thể": "eval/variants/variants_v1.yaml"}


def setup():
    os.environ.update(PLANNER_RAG_EXAMPLES="0", PLANNER_JUNK_FILTER="0", OPENAI_API_KEY="", OPENROUTER_API_KEY="", LANGCHAIN_TRACING_V2="false",
                      LLM_CACHE="", LLM_DAILY_CAP="1000000", PLANNER_CASCADE_MODEL="")
    logging.disable(logging.CRITICAL)


async def check(case):
    """→ (nhóm, [chi tiết sai]) cho 1 câu."""
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda
    from run import no_period

    from eval.planner_runtime import run_runtime_case
    from eval.run_ticket_semantics import plan_snapshot
    from src.agents import planner
    from src.agents.question_frames import FRAMES, read_frame

    ticket = planner.PlannerTicket(question=case["ticket"]["question"])
    copy = planner._working_copy(ticket)[0]
    frame = read_frame(copy)
    if frame is None:
        return "không nhớ (không đúng 1 tháng)", []
    month, calls = frame.period[0].month, []
    label = {**case["expected_analysis"]}

    def respond(_, **__):  # get_llm().bind(response_format=…)
        calls.append(1)
        if len(calls) > 2:
            raise RuntimeError("LLM bị gọi sau khi đã nhớ")
        return AIMessage(content=json.dumps(label if len(calls) == 1 else {"verdict": "match", "metric": label["metrics"][0], "quote": None}))

    planner.get_llm = lambda *a, **k: RunnableLambda(respond)
    FRAMES.attach_store(None)
    # Chỉ đổi con số tháng, giữ nguyên cách gõ quanh nó ("t10.2026", "t11 năm nay", "thang 9/26").
    spot = re.search(rf"(?<!\w)(?:tháng|thang|t)\s*0?({month})(?!\d)", ticket.question, re.IGNORECASE)
    if spot is None:
        return "script không đổi được tháng (gõ sai chữ tháng)", []

    async def ask(question, at):
        trace = await run_runtime_case({**case["ticket"], "question": question}, question_frames=True)
        built = trace["builder_result"]
        return no_period(plan_snapshot(built.plan, built.bindings), at) if built and built.plan else str(trace["errors"] or trace["response"])[:300]

    want = no_period(case["expected_plan"], month)
    if (first := await ask(ticket.question, month)) != want:
        return "tháng gốc đã hỏi lại / đề xuất, không ra plan ngay", [first[:200]]
    before, wrong = len(calls), []
    for other in {8, 9, 10, 11} - {month}:
        question = f"{ticket.question[:spot.start(1)]}{other}{ticket.question[spot.end(1):]}"
        if (got := await ask(question, other)) != want or len(calls) != before:
            wrong.append(f"T{other} {question!r} → {got[:200]}")
    return ("SAI", wrong) if wrong else ("đúng cả 3 tháng", [])


def work(cases):
    async def go():
        return [(name, case["id"], *await check(case)) for name, case in cases]
    return asyncio.run(go())


def main(args):
    from act_eval import load_cases

    started = time.time()
    cases = [(name, c) for name, path in SETS.items() for c in load_cases(ROOT / path) if c["expected_status"] == "ready"]
    with ProcessPoolExecutor(args.workers, initializer=setup) as pool:
        rows = [r for part in pool.map(work, [cases[i::args.workers * 3] for i in range(args.workers * 3)]) for r in part]
    summary = {name: dict(Counter(kind for n, _, kind, _ in rows if n == name)) for name in SETS}
    bad = [{"set": n, "id": i, "kind": k, "detail": d} for n, i, k, d in rows if d]
    (HERE / "check_memory.json").write_text(json.dumps({"summary": summary, "bad": bad}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for b in bad[:25]:
        print(b["kind"], b["set"], b["id"], b["detail"][0][:330])
    print(f"{time.time() - started:.0f}s")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=8)
    setup()
    main(parser.parse_args())
