"""Build eval/channels/channels_v1.yaml (act_eval format): "one number per channel" questions and their traps. $0, no LLM.

  python eval/channels/build_dataset.py            # write channels_v1.yaml
  python eval/channels/build_dataset.py --check    # exit 1 if channels_v1.yaml is stale (tests run this)

Then: python eval/ar12/act_eval.py run --dataset eval/channels/channels_v1.yaml --mode echo --output <json>

Labels were written before the code and before the first live run (2026-12-27). T cases are traps: shares, cost per order,
weekends and reconciled revenue have no per-channel table; "kênh Facebook" is a filter; "các kênh" is one total.
"""

import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from eval.run_ticket_semantics import plan_snapshot  # noqa: E402
from src.agents.planner_models import PlannerAnalysis  # noqa: E402
from src.services.ticket_adapters import LlmPlanner  # noqa: E402

OUT = Path(__file__).resolve().parent / "channels_v1.yaml"


ASK, REFUSE = "needs_clarification", "unsupported"
DOMAINS = {"ad_spend": ["marketing"], "attributed_revenue": ["marketing"], "reported_roas": ["marketing"],
           "reconciled_roas": ["marketing", "sales"]}


def reading(metric, start, end, scope="channel", *, grain="month", channels=None, without=None):
    return {"status": "ready", "intent": "query_metric", "domains": DOMAINS[metric], "metrics": [metric], "suggestions": [],
            "metric_scope": scope,
            "filters": {"grain": grain, "period_start": start, "period_end": end, "compare_start": None, "compare_end": None,
                        "channels": channels, "exclude_channels": without, "low_ratio": None}}


SEP, OCT, NOV = ("2026-09-01", "2026-10-01"), ("2026-10-01", "2026-11-01"), ("2026-11-01", "2026-12-01")
CASES = [
    # (id, category, style, question, reading, or what the app must do instead, reason)
    ("C01", "clear", "spoken", "chi phí quảng cáo theo từng kênh tháng 9/2026", reading("ad_spend", *SEP), "câu gốc của ý này"),
    ("C02", "clear", "no_diacritics", "chi phi quang cao theo tung kenh thang 11/2026", reading("ad_spend", *NOV), "không dấu"),
    ("C03", "clear", "spoken", "mỗi kênh tiêu hết bao nhiêu tiền quảng cáo trong tháng 10/2026?", reading("ad_spend", *OCT), "'mỗi kênh'"),
    ("C04", "clear", "abbrev", "doanh thu quy gán từng kênh t10/2026", reading("attributed_revenue", *OCT), "chỉ số khác, viết tắt"),
    ("C05", "clear", "spoken", "ROAS đối soát theo kênh tháng 10/2026", reading("reconciled_roas", *OCT), "2 nguồn: Σ doanh thu / Σ chi phí mỗi kênh"),
    ("C06", "clear", "spoken", "ROAS báo cáo của từng kênh tháng 9/2026", reading("reported_roas", *SEP), "ROAS 1 nguồn"),
    ("C07", "clear", "long", "Chi phí quảng cáo từng kênh từ tháng 8/2026 đến tháng 10/2026", reading("ad_spend", "2026-08-01", "2026-11-01"), "cộng dồn 3 tháng"),
    ("C08", "clear", "mixed", "ad spend by channel tháng 10/2026", reading("ad_spend", *OCT), "tiếng Anh"),
    ("C09", "clear", "spoken", "chi phí quảng cáo từng kênh tháng 10/2026, trừ Email", reading("ad_spend", *OCT, without=["email"]), "bỏ 1 kênh, còn lại vẫn từng kênh"),
    ("C10", "missing", "spoken", "chi phí quảng cáo theo từng kênh", ASK, "thiếu kỳ"),
    ("C11", "missing", "spoken", "doanh thu từng kênh tháng 10/2026", ASK, "doanh thu nào?"),
    ("C12", "clear", "spoken", "chi phí quảng cáo từng kênh tuần 42/2026", reading("ad_spend", "2026-10-12", "2026-10-19", grain="week"), "theo tuần"),
    ("T01", "trap", "spoken", "mỗi kênh chiếm bao nhiêu phần trăm chi phí quảng cáo tháng 10/2026", REFUSE, "tỉ trọng"),
    ("T02", "trap", "spoken", "doanh thu đối soát theo từng kênh tháng 10/2026", REFUSE, "Sales không có kênh"),
    ("T03", "trap", "abbrev", "CPA từng kênh tháng 10/2026", REFUSE, "chỉ số không có"),
    ("T04", "trap", "spoken", "chi phí quảng cáo cuối tuần theo từng kênh tháng 10/2026", REFUSE, "không tách được cuối tuần"),
    ("T05", "trap", "spoken", "chi phí quảng cáo từng kênh tháng 10/2026 trừ đi 20 triệu", REFUSE, "không có 1 con số để trừ"),
    ("T06", "trap", "spoken", "chi phí quảng cáo kênh Facebook tháng 10/2026", reading("ad_spend", *OCT, "total", channels=["facebook"]), "lọc 1 kênh"),
    ("T07", "trap", "spoken", "tổng chi phí quảng cáo các kênh tháng 10/2026", reading("ad_spend", *OCT, "total"), "1 số tổng"),
    ("T08", "trap", "spoken", "chi phí quảng cáo từng chiến dịch tháng 10/2026", reading("ad_spend", *OCT, "campaign"), "từng chiến dịch"),
]


def build() -> str:
    builder, expectations, cases = LlmPlanner(None), {}, []
    for sid, category, style, question, analysis, reason in CASES:
        case = {"id": f"CH_{sid}", "split": "held_out", "family": f"CH_{sid}", "category": category, "style": style, "source_id": sid,
                "ticket": {"question": question}, "expected_status": analysis if isinstance(analysis, str) else "ready", "label_reason": reason}
        if not isinstance(analysis, str):
            built = builder._build(PlannerAnalysis.model_validate_json(json.dumps(analysis)), 1)
            assert built.plan is not None, (sid, built)
            expectations[f"CH_E_{sid}"] = {"analysis": analysis, "plan": plan_snapshot(built.plan, built.bindings)}
            case["expectation"] = f"CH_E_{sid}"
        cases.append(case)
    data = {"version": 1, "dataset_id": "CH_v1", "authored_on": "2026-12-27", "review_status": "labels by Claude, not reviewed by Khuê yet",
            "expectations": expectations, "cases": cases}
    return ("# Per channel: evaluation-only. Never index these questions/labels in RAG or tune prompts on them.\n"
            "# GENERATED by eval/channels/build_dataset.py, do not edit by hand.\n"
            + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if channels_v1.yaml differs from a fresh build")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    text = build()
    if args.check:
        fresh = OUT.exists() and OUT.read_text(encoding="utf-8") == text
        print("channels_v1.yaml fresh" if fresh else "channels_v1.yaml STALE: python eval/channels/build_dataset.py")
        return 0 if fresh else 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT).as_posix()} cases={len(CASES)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
