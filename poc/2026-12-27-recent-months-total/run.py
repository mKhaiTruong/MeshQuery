"""Does "chi phí 2 tháng gần đây" end in every month + their sum, and do comparisons / trends stay what they are? First button always pressed.

  python poc/2026-12-27-recent-months-total/run.py --half a|b [--workers 5] [--output out.json] [--quiet]

Rows starting with "t" are traps: their reading must not change. Half b was kept aside. Dates count from the data snapshot (2026-12-05).
The labels were ONE total until Khuê said (2026-12-27) that a range means every month and their sum; "tổng …" is still one total.
PRESS_CACHE=replay costs nothing: the prompts did not change.
"""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOTAL, COMPARE, TREND, NONE = "query_metric", "compare_period", "trend_analysis", None
EACH = TREND  # từng tháng + dòng cộng
TWO, THREE, NOV = ("2026-10-01", "2026-12-01"), ("2026-09-01", "2026-12-01"), ("2026-11-01", "2026-12-01")
HALVES = {
    "a": [
        ("a01", "chi phí quảng cáo 2 tháng gần đây", EACH, *TWO), ("a02", "chi phí quảng cáo 3 tháng gần nhất", EACH, *THREE),
        ("a03", "doanh thu đối soát 2 tháng gần đây", EACH, *TWO), ("a04", "tổng chi phí 2 tháng gần nhất", TOTAL, *TWO),
        ("a05", "chi phí 2 tuần gần nhất", EACH, "2026-11-16", "2026-11-30"), ("a06", "chi phí tháng 10/2026 đến tháng 11/2026", EACH, *TWO),
        ("a07", "chi phí từ tháng 8 đến tháng 11/2026", EACH, "2026-08-01", "2026-12-01"),
        ("a08", "2 tuần gần đây Facebook tiêu bao nhiêu", EACH, "2026-11-16", "2026-11-30"),
        ("ta1", "so sánh chi phí quảng cáo 2 tháng gần nhất", COMPARE, *NOV), ("ta2", "chi phí 2 tháng gần đây tăng hay giảm", COMPARE, *NOV),
        ("ta3", "xu hướng chi phí 3 tháng gần nhất", TREND, *THREE), ("ta4", "diễn biến chi phí quảng cáo 3 tháng gần nhất", TREND, *THREE),
        ("ta5", "chi phí từng tháng trong 3 tháng gần nhất", TREND, *THREE),
    ],
    "b": [
        ("b01", "doanh thu quy gán 2 tháng vừa qua", EACH, *TWO), ("b02", "TikTok chi bao nhiêu trong 3 tháng qua", EACH, *THREE),
        ("b03", "doanh thu đối soát 4 tuần gần nhất", EACH, "2026-11-02", "2026-11-30"), ("b04", "chi phi quang cao 2 thang gan day", EACH, *TWO),
        ("b05", "ad spend last 3 months", EACH, *THREE), ("b06", "cho tôi xem chi phí quảng cáo của Facebook 2 tháng gần nhất", EACH, *TWO),
        ("b07", "chi phí tuần 45/2026 đến tuần 48/2026", EACH, "2026-11-02", "2026-11-30"),
        ("b08", "tổng doanh thu đối soát 3 tháng gần đây", TOTAL, *THREE), ("b09", "chi phí từ tháng 9 đến tháng 11/2026 là bao nhiêu", EACH, *THREE),
        ("b10", "chi phí Google và Facebook 2 tháng gần đây", EACH, *TWO),
        ("tb1", "chi phí 2 tháng gần đây thay đổi thế nào", COMPARE, *NOV), ("tb2", "biến động chi phí 3 tháng gần nhất", TREND, *THREE),
        ("tb3", "chi phí quảng cáo theo từng tuần 4 tuần gần nhất", TREND, "2026-11-02", "2026-11-30"),
        ("tb4", "chi phí nhân sự 2 tháng gần đây", NONE, None, None),
    ],
}


def work(half, shard, of):
    sys.path[:0] = [str(ROOT), str(ROOT / "eval"), str(ROOT / "poc" / "2026-12-27-relative-periods")]
    from press_first import press

    from eval.profiles import apply_profile

    apply_profile("baseline")
    os.environ["LLM_CACHE"] = os.environ.get("PRESS_CACHE", "readwrite")
    os.environ.setdefault("LLM_CACHE_DIR", str(ROOT / "eval" / ".llm_cache"))
    os.environ.setdefault("PLANNER_RAG_EMBED_CACHE_DIR", str(ROOT / "eval" / ".embed_cache"))
    rows = []
    for sid, question, intent, start, end in HALVES[half][shard::of]:
        try:
            got = asyncio.run(press(question))
        except Exception as error:  # phát lại gặp lời gọi chưa ghi: chỉ câu đó hỏng, không mất cả nhóm
            got = {"presses": [], "end": f"{type(error).__name__}: {error}"[:160], "period": None, "intent": None}
        planned = got["end"] == "awaiting_plan_approval"
        ok = not planned if intent is None else planned and got["intent"] == intent and got["period"] == [start, end]
        rows.append({"id": sid, "question": question, "want": [intent, start, end], **got, "ok": ok})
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
    asked, traps = [r for r in rows if not r["id"].startswith("t")], [r for r in rows if r["id"].startswith("t")]
    print(f"half {args.half}: ranges {sum(r['ok'] for r in asked)}/{len(asked)} · traps {sum(r['ok'] for r in traps)}/{len(traps)} · presses {sum(len(r['presses']) for r in rows)}")


if __name__ == "__main__":
    main()
