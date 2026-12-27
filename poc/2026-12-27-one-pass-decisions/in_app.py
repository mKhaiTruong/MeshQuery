"""Whole turn (Manager's question → plan or refusal) with the decision model on and off, one after the other. Real AI, nothing cached, about $0.03.

  python poc/2026-12-27-one-pass-decisions/in_app.py [--repeats 2]
"""

import argparse
import asyncio
import logging
import os
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "eval")]
os.environ["LLM_CACHE"] = ""
from eval.ar12 import act_eval  # noqa: E402, F401 — loads .env and pins the eval settings
from eval.planner_runtime import run_runtime_case  # noqa: E402

os.environ["LLM_CACHE"] = ""
logging.disable(logging.CRITICAL)
QUESTIONS = {
    "một chỉ số": ["Tổng chi phí quảng cáo tháng 10/2026", "ROAS đối soát tháng 9/2026 là bao nhiêu", "doanh thu quy gán Facebook tháng 11/2026", "chi phí quảng cáo Google tháng 9/2026"],
    "bị từ chối": ["lợi nhuận tháng 10/2026 là bao nhiêu", "chi phí vận chuyển tháng 10/2026", "tồn kho cuối tháng 10/2026 còn bao nhiêu", "tiền mặt còn lại cuối tháng 10/2026"],
}


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repeats", type=int, default=2)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    await run_runtime_case({"question": "Tổng chi phí quảng cáo tháng 8/2026"})  # lượt đầu mở kết nối, không tính
    for group, questions in QUESTIONS.items():
        times, status = {"off": [], "on": []}, {"off": [], "on": []}
        for turn in range(args.repeats):
            for question in questions:
                for arm in ("off", "on") if turn % 2 else ("on", "off"):
                    os.environ["PLANNER_DECISION_MODEL"] = "typesafe/jev-1.16" if arm == "on" else ""
                    trace = await run_runtime_case({"question": question})
                    times[arm].append(trace["planner_ms"] / 1000)
                    status[arm].append((trace["response"].get("ticket") or {}).get("status"))
        off, on = (statistics.median(times[arm]) for arm in ("off", "on"))
        print(f"{group}: tắt {off:.2f}s · bật {on:.2f}s · {100 * (on - off) / off:+.0f}% | cùng kết quả {sum(a == b for a, b in zip(status['off'], status['on'], strict=True))}/{len(status['on'])}")


if __name__ == "__main__":
    asyncio.run(main())
