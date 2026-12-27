"""A Manager who only ever presses the first button: does "tuần trước" / "3 tháng gần nhất" end in a plan for the right dates? Real AI, ~$0.04.

  python poc/2026-12-27-relative-periods/press_first.py --half a|b [--workers 5] [--output out.json] [--quiet]

Dates are counted from the data snapshot (2026-12-05, catalog/data_products.yaml), like "năm nay". Half b was kept aside.
Each worker is its own process: the eval harness swaps globals and is not safe inside one.
"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NOV, W48, SEP_NOV = ("2026-11-01", "2026-12-01"), ("2026-11-23", "2026-11-30"), ("2026-09-01", "2026-12-01")
HALVES = {
    "a": [
        ("r01", "chi phí quảng cáo tháng trước là bao nhiêu", *NOV), ("r02", "doanh thu đối soát tháng rồi", *NOV),
        ("r03", "top 3 chiến dịch chi nhiều nhất tháng trước", *NOV), ("r04", "ROAS đối soát của Facebook tháng vừa rồi", *NOV),
        ("r05", "xu hướng chi phí quảng cáo 3 tháng gần nhất", *SEP_NOV), ("r06", "chi phí quảng cáo tuần trước", *W48),
        ("r07", "kênh nào tốn nhất tuần vừa rồi", *W48), ("r11", "campaign nào ROAS đối soát dưới 2 tháng trước", *NOV),
        ("r12", "chi phi quang cao thang truoc", *NOV), ("r13", "last month ad spend", *NOV), ("r14", "tháng trước TikTok tiêu bao nhiêu tiền quảng cáo", *NOV),
        ("t01", "chi phí quảng cáo tháng 10/2026 so với tháng trước", "2026-10-01", "2026-11-01"),
        ("t02", "chi phí quảng cáo tuần 45/2026", "2026-11-02", "2026-11-09"),
    ],
    "b": [
        ("b01", "doanh thu đối soát tuần rồi", *W48), ("b02", "tuần vừa qua Facebook tốn bao nhiêu", *W48), ("b03", "last week reported ROAS", *W48),
        ("b04", "chi phí quảng cáo 2 tháng gần đây", "2026-10-01", "2026-12-01"), ("b05", "biến động doanh thu quy gán 3 tháng qua", *SEP_NOV),
        ("b06", "xu hướng chi phí quảng cáo 4 tuần gần nhất", "2026-11-02", "2026-11-30"),
        ("b07", "chiến dịch nào ROAS báo cáo cao nhất tháng vừa qua", *NOV), ("b08", "chi phi quang cao tuan truoc cua google", *W48),
        ("b09", "tháng rồi Email chi hết bao nhiêu", *NOV), ("b10", "top 2 kênh chi nhiều nhất tuần trước", *W48),
        ("b11", "doanh thu đối soát tháng trước nữa", "2026-10-01", "2026-11-01"), ("b12", "chi phí quảng cáo tháng trước so với tháng trước đó", *NOV),
    ],
}


async def press(question):
    from eval.planner_runtime import MANAGER_ID, bearer_headers, run_runtime_case
    from src.agents.ask_back_buttons import is_prompt

    seen = {"presses": [], "end": None, "period": None, "intent": None}

    async def go_on(client, trace):
        view = trace["response"]
        for _ in range(4):
            error, status = view.get("error") or {}, view["ticket"]["status"]
            seen["end"] = status
            if status == "awaiting_plan_approval":
                analysis = trace["planner_run"].analysis
                read = analysis.proposed or analysis
                seen.update(period=[str(read.filters.period_start), str(read.filters.period_end)], intent=str(read.intent))
                return
            buttons = [chip for chip in error.get("suggestions") or [] if not is_prompt(chip)]
            if status != "needs_clarification" or not (error.get("proposal") or buttons) or len(seen["presses"]) == 3:
                return
            body = {"confirm": True} if error.get("proposal") else {"choice": buttons[0]}
            seen["presses"].append("Yes" if error.get("proposal") else buttons[0])
            reply = await client.post(f"/api/v1/tickets/{view['ticket']['ticket_id']}/clarification", json=body, headers=bearer_headers(MANAGER_ID))
            if reply.status_code != 200:
                seen["end"] = f"http_{reply.status_code}"
                return
            view = reply.json()

    trace = await run_runtime_case({"question": question, "grain": "month"}, continue_ticket=go_on)
    if seen["end"] is None:  # không có lượt hỏi lại nào
        analysis = trace["planner_run"].analysis
        seen.update(end=trace["response"]["ticket"]["status"], intent=str(analysis.intent))
        if analysis.filters:
            seen["period"] = [str(analysis.filters.period_start), str(analysis.filters.period_end)]
    return seen


def work(half, shard, of):
    sys.path[:0] = [str(ROOT), str(ROOT / "eval")]
    from eval.profiles import apply_profile

    apply_profile("baseline")
    os.environ["LLM_CACHE"] = os.environ.get("PRESS_CACHE", "readwrite")
    os.environ.setdefault("LLM_CACHE_DIR", str(ROOT / "eval" / ".llm_cache"))
    os.environ.setdefault("PLANNER_RAG_EMBED_CACHE_DIR", str(ROOT / "eval" / ".embed_cache"))
    rows = []
    for sid, question, start, end in HALVES[half][shard::of]:
        got = asyncio.run(press(question))
        rows.append({"id": sid, "question": question, "want": [start, end], **got, "ok": got["end"] == "awaiting_plan_approval" and got["period"] == [start, end]})
    print("ROWS" + json.dumps(rows, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--half", choices=list(HALVES), required=True)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--output", default=None)
    parser.add_argument("--quiet", action="store_true", help="only the score, for the half kept aside")
    parser.add_argument("--shard", type=int, default=None, help=argparse.SUPPRESS)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.shard is not None:
        return work(args.half, args.shard, args.workers)
    jobs = [subprocess.Popen([sys.executable, "-X", "utf8", __file__, "--half", args.half, "--workers", str(args.workers), "--shard", str(i)],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", cwd=ROOT) for i in range(args.workers)]
    rows = []
    for job in jobs:
        lines = [line for line in job.communicate()[0].splitlines() if line.startswith("ROWS")]
        rows += json.loads(lines[0][4:]) if lines else [{"id": "?", "ok": False, "question": "a worker crashed", "presses": []}]
    rows.sort(key=lambda row: row["id"])
    if args.output:
        Path(args.output).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    if not args.quiet:
        for row in rows:
            print("OK " if row["ok"] else "SAI", row["id"], row["question"], "→", " · ".join(row["presses"]) or "(không bấm)", "→", row.get("end"), row.get("intent"), row.get("period"))
    asked = [row for row in rows if not row["id"].startswith("t")]
    print(f"half {args.half}: right {sum(r['ok'] for r in asked)}/{len(asked)} · presses {sum(len(r['presses']) for r in asked)}"
          f" · fixed periods {sum(r['ok'] for r in rows if r['id'].startswith('t'))}/{len(rows) - len(asked)}")


if __name__ == "__main__":
    main()
