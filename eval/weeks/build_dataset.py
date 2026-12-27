"""Build eval/weeks/weeks_v1.yaml (act_eval format): questions asked in weeks, and ranges with a year at both ends. $0, no LLM.

  python eval/weeks/build_dataset.py            # write weeks_v1.yaml
  python eval/weeks/build_dataset.py --check    # exit 1 if weeks_v1.yaml is stale (tests run this)

Then: python eval/ar12/act_eval.py run --dataset eval/weeks/weeks_v1.yaml --mode echo --output <json>

The Manager screen always sends grain "month", so every ticket here keeps that default: the words must win.
Labels were written before the first live run (W11 corrected after it, see its comment). The seed data covers 01/08 to 30/11/2026 (whole ISO weeks W32 to W48).
"""

import argparse
import json
import sys
from datetime import date
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from eval.run_ticket_semantics import plan_snapshot  # noqa: E402
from src.agents.capability_parameters import trend_windows  # noqa: E402
from src.agents.planner_models import PlannerAnalysis  # noqa: E402
from src.services.ticket_adapters import LlmPlanner  # noqa: E402

OUT = Path(__file__).resolve().parent / "weeks_v1.yaml"


def reading(intent, metric, start, end, *, grain="week", channels=None, compare=(None, None), **extra):
    domains = {"ad_spend": ["marketing"], "attributed_revenue": ["marketing"], "reconciled_revenue": ["sales"],
               "reconciled_roas": ["marketing", "sales"]}[metric]
    if intent == "trend_analysis":
        windows = trend_windows(date.fromisoformat(start), date.fromisoformat(end), grain, minimum=3, maximum=12)
        extra["trend_periods"] = [[first.isoformat(), last.isoformat()] for first, last in windows]
    return {"status": "ready", "intent": intent, "domains": domains, "metrics": [metric], "suggestions": [],
            "filters": {"grain": grain, "period_start": start, "period_end": end, "compare_start": compare[0],
                        "compare_end": compare[1], "channels": channels, "exclude_channels": None, "low_ratio": None}, **extra}


TOTAL = {"metric_scope": "total"}
CASES = [
    # (id, category, style, question, reading or None = the app must ask back, reason)
    ("W01", "clear", "spoken", "doanh thu đối soát tuần 40/2026",
     reading("query_metric", "reconciled_revenue", "2026-09-28", "2026-10-05", **TOTAL), "1 tuần ISO, tổng"),
    ("W02", "clear", "spoken", "doanh thu đối soát tuần 36/2026 đến tuần 38/2026",
     reading("query_metric", "reconciled_revenue", "2026-08-31", "2026-09-21", **TOTAL), "3 tuần liền, cộng dồn"),
    ("W03", "clear", "no_diacritics", "chi phi qc fb tuan 42/2026",
     reading("query_metric", "ad_spend", "2026-10-12", "2026-10-19", channels=["facebook"], **TOTAL), "không dấu + viết tắt"),
    ("W04", "clear", "long", "Tổng chi phí quảng cáo từ tháng 8/2026 đến tháng 10/2026",
     reading("query_metric", "ad_spend", "2026-08-01", "2026-11-01", grain="month", **TOTAL), "đủ năm 2 đầu = 1 khoảng"),
    ("W05", "clear", "abbrev", "doanh thu quy gán google t9/2026 tới t11/2026",
     reading("query_metric", "attributed_revenue", "2026-09-01", "2026-12-01", grain="month", channels=["google"], **TOTAL),
     "đủ năm 2 đầu, viết tắt"),
    ("W06", "clear", "long", "Xu hướng chi phí quảng cáo theo tuần từ tuần 41/2026 đến tuần 44/2026",
     reading("trend_analysis", "ad_spend", "2026-10-05", "2026-11-02"), "4 tuần liền, từng tuần"),
    ("W07", "clear", "spoken", "cho mình xem diễn biến ROAS đối soát của Google theo từng tuần, tuần 36/2026 đến tuần 40/2026",
     reading("trend_analysis", "reconciled_roas", "2026-08-31", "2026-10-05", channels=["google"]), "5 tuần liền, có kênh"),
    ("W08", "clear", "spoken", "so sánh chi phí quảng cáo tuần 40/2026 với tuần 41/2026",
     reading("compare_period", "ad_spend", "2026-10-05", "2026-10-12", compare=("2026-09-28", "2026-10-05")), "so 2 tuần"),
    ("W09", "clear", "spoken", "top 3 chiến dịch chi nhiều tiền quảng cáo nhất tuần 45/2026",
     reading("rank_metric", "ad_spend", "2026-11-02", "2026-11-09", ranking={"limit": 3, "direction": "desc"}), "xếp hạng trong 1 tuần"),
    ("W10", "missing", "spoken", "xu hướng chi phí quảng cáo theo tuần trong tháng 10/2026", None, "tháng 10 không chia chẵn tuần → hỏi lại"),
    # First label (written before the live run) was "ask back"; the app answered October against August, which is the right reading.
    ("W11", "clear", "spoken", "từ tháng 8/2026 đến tháng 10/2026 chi phí quảng cáo tăng bao nhiêu?",
     reading("compare_period", "ad_spend", "2026-10-01", "2026-11-01", grain="month", compare=("2026-08-01", "2026-09-01")),
     "mức tăng giữa 2 đầu = so T10 với T8; ra tổng là số sai"),
    ("W12", "missing", "abbrev", "chi phí quảng cáo tuần 40", None, "thiếu năm"),
    # Added with the "range and nothing else = one total" rule, before their first live run.
    ("W13", "clear", "abbrev", "dt đối soát t8-t10/2026",
     reading("query_metric", "reconciled_revenue", "2026-08-01", "2026-11-01", grain="month", **TOTAL), "năm chỉ ghi ở cuối, không có chữ xu hướng"),
    ("W14", "clear", "no_diacritics", "chi phi qc google tu tuan 40/2026 den tuan 43/2026",
     reading("query_metric", "ad_spend", "2026-09-28", "2026-10-26", channels=["google"], **TOTAL), "khoảng tuần, có kênh, không dấu"),
    ("W15", "clear", "spoken", "theo dõi chi phí quảng cáo tuần 40/2026 đến tuần 43/2026",
     reading("trend_analysis", "ad_spend", "2026-09-28", "2026-10-26"), "'theo dõi' = xem từng tuần, không gộp"),
]


def build() -> str:
    builder, expectations, cases = LlmPlanner(None), {}, []
    for sid, category, style, question, analysis, reason in CASES:
        case = {"id": f"WK_{sid}", "split": "held_out", "family": f"WK_{sid}", "category": category, "style": style, "source_id": sid,
                "ticket": {"question": question}, "expected_status": "ready" if analysis else "needs_clarification", "label_reason": reason}
        if analysis:
            built = builder._build(PlannerAnalysis.model_validate_json(json.dumps(analysis)), 1)
            assert built.plan is not None, (sid, built)
            expectations[f"WK_E_{sid}"] = {"analysis": analysis, "plan": plan_snapshot(built.plan, built.bindings)}
            case["expectation"] = f"WK_E_{sid}"
        cases.append(case)
    data = {"version": 1, "dataset_id": "WK_v1", "authored_on": "2026-12-27", "review_status": "labels by Claude, not reviewed by Khuê yet",
            "expectations": expectations, "cases": cases}
    return ("# Weeks and ranges: evaluation-only. Never index these questions/labels in RAG or tune prompts on them.\n"
            "# GENERATED by eval/weeks/build_dataset.py, do not edit by hand.\n"
            + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if weeks_v1.yaml differs from a fresh build")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    text = build()
    if args.check:
        fresh = OUT.exists() and OUT.read_text(encoding="utf-8") == text
        print("weeks_v1.yaml fresh" if fresh else "weeks_v1.yaml STALE: python eval/weeks/build_dataset.py")
        return 0 if fresh else 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(ROOT).as_posix()} cases={len(CASES)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
