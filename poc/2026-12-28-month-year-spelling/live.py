"""Ask the real AI the same question in several spellings: does it go straight through, and how long does it take? ~$0.01.

    python live.py --cache readwrite     (replay = $0)
"""

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
parser.add_argument("--cache", choices=["readwrite", "replay", "off"], default="replay")
args = parser.parse_args()
os.environ.update(LLM_CACHE="" if args.cache == "off" else args.cache, LLM_CACHE_DIR=str(ROOT / "eval" / ".llm_cache"))

from src.agents.planner import PlannerTicket, analyze_ticket  # noqa: E402

CASES = [
    ("chi phí quảng cáo tháng 10 - 2026", "ready"), ("chi phí quảng cáo t10, 2026", "ready"), ("tháng 10 (2026) tốn bao nhiêu tiền quảng cáo", "ready"), ("top 3 campaign chi nhiều nhất tháng10/2026", "ready"),
    ("so sánh chi phí quảng cáo tháng 9 - 2026 với tháng 10 - 2026", "ready"), ("doanh thu đối soát quý 4 - 2026", "needs_clarification"), ("roas đối soát tháng 10. 2026", "ready"),
    ("campaign nào chi trên 200 triệu tháng 10 - 2026", "ready"), ("chi phí quảng cáo tháng 10", "needs_clarification"), ("chi phí quảng cáo tháng 10 - 20 triệu", None),
]


async def main() -> int:
    good = 0
    for question, want in CASES:
        started = time.perf_counter()
        analysis = (await analyze_ticket(PlannerTicket(question=question))).analysis
        ok = want is None or analysis.status == want
        good += ok
        filters = analysis.filters
        print("OK  " if ok else "SAI ", f"{time.perf_counter() - started:4.1f}s", question, "→", str(analysis.status), ",".join(analysis.metrics), f"{filters.period_start}..{filters.period_end}" if filters else "", analysis.suggestions or "", flush=True)
    print(f"{good}/{len(CASES)}")
    return good != len(CASES)


raise SystemExit(asyncio.run(main()))
