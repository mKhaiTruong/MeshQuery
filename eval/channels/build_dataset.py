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

ASK, REFUSE = "needs_clarification", "unsupported"
DOMAINS = {"ad_spend": ["marketing"], "attributed_revenue": ["marketing"], "reported_roas": ["marketing"],
           "reconciled_roas": ["marketing", "sales"], "reconciled_revenue": ["sales"]}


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


def grouped(intent, metric, start, end, *, base=(None, None), scope="channel", channels=None, **extra):
    """Compare / trend / rank / filter read per channel."""
    return {**reading(metric, start, end, scope, channels=channels), "intent": intent, **extra,
            "filters": {**reading(metric, start, end, channels=channels)["filters"], "compare_start": base[0], "compare_end": base[1]}}


def months(first, last):
    return [[f"2026-{m:02d}-01", f"2026-{m + 1:02d}-01"] for m in range(first, last + 1)]


EVERY = 4  # "kênh nào … nhất" không nói mấy kênh → xếp hết các kênh, 2 kênh bằng nhau thì thấy ngay
TOP, LOW = {"limit": EVERY, "direction": "desc"}, {"limit": EVERY, "direction": "asc"}
# v2: so sánh / xu hướng / xếp hạng / lọc theo kênh. Trước khi làm (2026-12-27, AI thật): 0/10 câu P01–P10 đúng, 6 câu ra từng chiến dịch mà không báo.
CASES_V2 = [
    ("P01", "clear", "spoken", "So sánh chi phí quảng cáo từng kênh tháng 10/2026 với tháng 9/2026",
     grouped("compare_period", "ad_spend", *OCT, base=SEP), "so 2 tháng, 1 nguồn"),
    ("P02", "clear", "spoken", "ROAS đối soát theo từng kênh tháng 10/2026 so với tháng 9/2026",
     grouped("compare_period", "reconciled_roas", *OCT, base=SEP), "so 2 tháng, 2 nguồn"),
    ("P03", "clear", "spoken", "Xu hướng chi phí quảng cáo theo từng kênh từ tháng 8/2026 đến tháng 11/2026",
     grouped("trend_analysis", "ad_spend", "2026-08-01", "2026-12-01", trend_periods=months(8, 11)), "xu hướng 4 tháng"),
    ("P04", "clear", "spoken", "diễn biến ROAS báo cáo của từng kênh từ tháng 8 đến tháng 10/2026",
     grouped("trend_analysis", "reported_roas", "2026-08-01", "2026-11-01", trend_periods=months(8, 10)), "'diễn biến'"),
    ("P05", "clear", "spoken", "doanh thu quy gán mỗi kênh tháng 11/2026 tăng hay giảm so với tháng 10/2026",
     grouped("compare_period", "attributed_revenue", *NOV, base=OCT), "'tăng hay giảm'"),
    ("P06", "clear", "spoken", "kênh nào tốn nhiều chi phí quảng cáo nhất tháng 10/2026?", grouped("rank_metric", "ad_spend", *OCT, ranking=TOP), "Facebook = Google = 400tr"),
    ("P07", "clear", "spoken", "kênh nào có ROAS báo cáo thấp nhất tháng 9/2026?", grouped("rank_metric", "reported_roas", *SEP, ranking=LOW), "thấp nhất"),
    ("P08", "clear", "spoken", "top 2 kênh doanh thu quy gán cao nhất tháng 10/2026",
     grouped("rank_metric", "attributed_revenue", *OCT, ranking={"limit": 2, "direction": "desc"}), "nói rõ 2 kênh"),
    ("P09", "clear", "spoken", "kênh nào chi quảng cáo trên 300 triệu tháng 10/2026",
     grouped("filter_metric", "ad_spend", *OCT, threshold={"operator": "gt", "value": "300000000", "unit": "VND"}), "lọc theo ngưỡng"),
    ("P10", "clear", "spoken", "xếp hạng các kênh theo ROAS đối soát tháng 10/2026", grouped("rank_metric", "reconciled_roas", *OCT, ranking=TOP), "không nói mấy kênh → hết"),
    ("P11", "clear", "no_diacritics", "kenh nao chi nhieu tien quang cao nhat thang 11/2026", grouped("rank_metric", "ad_spend", *NOV, ranking=TOP), "không dấu"),
    ("P12", "missing", "spoken", "kênh nào có doanh thu quy gán cao nhất", ASK, "thiếu kỳ"),
    ("P13", "missing", "spoken", "kênh nào có ROAS thấp nhất tháng 10/2026", ASK, "ROAS nào?"),
    ("P14", "clear", "long", "Trong Facebook và Google, kênh nào chi quảng cáo nhiều nhất tháng 10/2026?",
     grouped("rank_metric", "ad_spend", *OCT, channels=["facebook", "google"], ranking=TOP), "chỉ xếp trong 2 kênh"),
    ("U01", "trap", "spoken", "kênh nào có doanh thu đối soát cao nhất tháng 10/2026?", REFUSE, "Sales không có kênh"),
    ("U02", "trap", "spoken", "chiến dịch nào tốn chi phí quảng cáo nhất ở mỗi kênh tháng 10/2026", REFUSE, "xếp hạng trong từng nhóm: chưa có"),
    ("U03", "trap", "spoken", "Xu hướng chi phí quảng cáo kênh Google từ tháng 8/2026 đến tháng 11/2026",
     grouped("trend_analysis", "ad_spend", "2026-08-01", "2026-12-01", scope=None, channels=["google"], trend_periods=months(8, 11)), "lọc 1 kênh, vẫn từng chiến dịch"),
    ("U04", "trap", "spoken", "So sánh chi phí quảng cáo tháng 9/2026 và tháng 10/2026 của tất cả các kênh",
     grouped("compare_period", "ad_spend", *OCT, base=SEP, scope=None), "'tất cả các kênh' = không lọc (như AR12 N07)"),
    ("U05", "trap", "spoken", "chiến dịch nào có ROAS báo cáo cao nhất kênh Facebook tháng 10/2026",
     grouped("rank_metric", "reported_roas", *OCT, scope=None, channels=["facebook"], ranking={"limit": 1, "direction": "desc"}), "hỏi chiến dịch"),
    ("U06", "trap", "spoken", "kênh nào có CPM thấp nhất tháng 10/2026", REFUSE, "chỉ số không có"),
]
DATASETS = {"channels_v1": ("CH", CASES), "channels_v2": ("CG", CASES_V2)}


def build(name: str, datasets: dict, script: str, title: str) -> str:
    """Return the YAML text of one question set; other sets (eval/spending) share it."""
    builder, expectations, cases = LlmPlanner(None), {}, []
    prefix, rows = datasets[name]
    for sid, category, style, question, analysis, reason in rows:
        case = {"id": f"{prefix}_{sid}", "split": "held_out", "family": f"{prefix}_{sid}", "category": category, "style": style, "source_id": sid,
                "ticket": {"question": question}, "expected_status": analysis if isinstance(analysis, str) else "ready", "label_reason": reason}
        if not isinstance(analysis, str):
            built = builder._build(PlannerAnalysis.model_validate_json(json.dumps(analysis)), 1)
            assert built.plan is not None, (sid, built)
            expectations[f"{prefix}_E_{sid}"] = {"analysis": analysis, "plan": plan_snapshot(built.plan, built.bindings)}
            case["expectation"] = f"{prefix}_E_{sid}"
        cases.append(case)
    data = {"version": 1, "dataset_id": f"{prefix}_{name[-2:]}", "authored_on": "2026-12-27", "review_status": "labels by Claude, not reviewed by Khuê yet",
            "expectations": expectations, "cases": cases}
    return (f"# {title}: evaluation-only. Never index these questions/labels in RAG or tune prompts on them.\n"
            f"# GENERATED by {script}, do not edit by hand.\n"
            + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120))


def run(file: Path, datasets: dict, title: str) -> int:
    """Command line of a question set: write its files, or --check them."""
    here = file.resolve().parent
    script = file.resolve().relative_to(ROOT).as_posix()
    parser = argparse.ArgumentParser(description=f"{title}: build the question set")
    parser.add_argument("--check", action="store_true", help="exit 1 if a dataset differs from a fresh build")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    stale = 0
    for name, (_, rows) in datasets.items():
        out, text = here / f"{name}.yaml", build(name, datasets, script, title)
        if args.check:
            fresh = out.exists() and out.read_text(encoding="utf-8") == text
            print(f"{name}.yaml fresh" if fresh else f"{name}.yaml STALE: python {script}")
            stale += not fresh
            continue
        out.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {out.relative_to(ROOT).as_posix()} cases={len(rows)}")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(run(Path(__file__), DATASETS, "Per channel"))
