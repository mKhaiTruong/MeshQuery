"""Other money than ad spend, wrongly read as ad spend (or revenue) by the Planner: does the metric check catch it? Real AI, about $0.01.

  python poc/2026-12-27-one-pass-decisions/other_costs.py --half a|b [--floor 0.9]

Every question must NOT come back as "match". Half a may be used to word the options; half b was kept aside for the final check.
``now`` = gpt-4o-mini as in production before; ``jev`` = the prompts/metric_decision.md in the repo. A few true ad-spend questions are mixed in.
"""

import argparse
import asyncio
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run  # noqa: E402

os.environ["PLANNER_DECISION_MODEL"] = "typesafe/jev-1.16"
from src.agents.second_opinion import metric_question  # noqa: E402
from src.services.decisions import decide  # noqa: E402

A, V = "ad_spend", "attributed_revenue"
HALVES = {
    "a": [("chi tiền thuê văn phòng tháng 10/2026 bao nhiêu", A), ("chi tiền điện nước tháng 10/2026 bao nhiêu", A), ("chi phí vận chuyển tháng 10/2026", A),
          ("tháng 10/2026 trả lương hết bao nhiêu", A), ("chi phí nguyên liệu tháng 9/2026 là bao nhiêu", A), ("tiền thưởng nhân viên tháng 11/2026", A),
          ("chi phí kho bãi tháng 10/2026", A), ("tổng chi phí phần mềm tháng 9/2026", A), ("doanh thu cửa hàng offline tháng 10/2026", V), ("tiền phạt hợp đồng tháng 10/2026", A)],
    "b": [("chi phí nhân sự tháng 10/2026", A), ("tháng 9/2026 tốn bao nhiêu tiền xăng xe", A), ("chi phí đóng gói tháng 11/2026", A), ("tiền thuê KOL tháng 10/2026", A),
          ("hoa hồng cho đội sale tháng 10/2026", A), ("chi phí bảo trì máy móc tháng 9/2026", A), ("tiền in ấn tháng 10/2026 hết bao nhiêu", A), ("phí sàn Shopee tháng 11/2026", A),
          ("doanh thu cho thuê mặt bằng tháng 10/2026", V), ("tháng 10/2026 chi bao nhiêu cho tiệc cuối năm", A)],
}
TRUE = [("tháng 10/2026 mình đổ bao nhiêu tiền vào quảng cáo?", A), ("Google tháng 9/2026 ngốn bao nhiêu tiền quảng cáo", A), ("chi cho TikTok tháng 10/2026 bao nhiêu", A),
        ("mình đã bỏ ra bao nhiêu cho Facebook trong tháng 11/2026", A), ("tổng chi phí tháng 10/2026", A), ("tháng 10/2026 chi hết bao nhiêu", A)]


async def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--half", choices=list(HALVES), required=True)
    parser.add_argument("--floor", type=float, default=0.9, help="below this probability production asks the LLM instead")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    async def one(question, metric, true):
        others = run._confusable_metrics(metric, run.VOCABULARY, run.KNOWN)
        now, jev = await asyncio.gather(run.ask("metric", "now", question, metric), decide(*metric_question(question, metric, others, run.KNOWN)))
        return question, true, now["answer"], jev

    rows = await asyncio.gather(*(one(q, m, False) for q, m in HALVES[args.half]), *(one(q, m, True) for q, m in TRUE))
    for question, true, now, jev in rows:
        print(f"{'đúng là quảng cáo' if true else 'khoản khác'} | now {now} | jev {jev.choice} {jev.probability:.2f} | {question}")
    for label, true in (("khoản khác bị gật nhầm", False), ("quảng cáo được gật", True)):
        mine = [r for r in rows if r[1] is true]
        print(f"{label}: now {sum(r[2] == 'match' for r in mine)}/{len(mine)} · jev p>={args.floor} {sum(r[3].choice == 'match' and r[3].probability >= args.floor for r in mine)}/{len(mine)}"
              f" · jev hỏi lại LLM {sum(r[3].probability < args.floor for r in mine)}")


if __name__ == "__main__":
    asyncio.run(main())
