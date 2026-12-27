"""Build eval/human_ladder/ladder_v1.yaml (act_eval format) from questions_v1.yaml + labels_v1.yaml. $0, no LLM.

  python eval/human_ladder/build_dataset.py            # write ladder_v1.yaml
  python eval/human_ladder/build_dataset.py --check    # exit 1 if ladder_v1.yaml is stale (tests run this)

Then: python eval/ar12/act_eval.py run --dataset eval/human_ladder/ladder_v1.yaml --mode echo --output <json>

One case per question (40 intents x 4 levels = 160), id HL_<intent>_<level>, family HL_<intent> (all 4 levels of one
intent share a family, so --only Q06 runs the whole ladder of that intent).

Expected status per question (the label is written for the `lich_su` level):
- intent labelled ready + the question has no year → needs_clarification (`derived: missing_year`). The app asks the
  year (with a one-click proposal when the data holds that month in one year), and act_eval passes any ask-back.
- every other level keeps the intent's label. Unsupported stays unsupported without a year: nothing to ask when the
  app cannot answer anyway.
- BEYOND_TEMPLATE (Q01 per-channel rows): the wanted plan does not exist
  in the template pool, so the expected plan is a sentinel no built plan can equal → FAIL until a template/feature
  lands (IDEAS "Mở rộng SQL pool"); then replace the sentinel with the real plan. Q10 left this list on 2026-12-27:
  its plan holds the latest 12 whole weeks plus ``asked_range``.
Ready plans are derived from the hand-written analysis by the plan builder, same as AR12 / HO1.
"""

import argparse
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from eval.run_ticket_semantics import plan_snapshot  # noqa: E402
from src.agents.planner_models import PlannerAnalysis  # noqa: E402
from src.models.report_context import AskedRange  # noqa: E402
from src.services.ticket_adapters import LlmPlanner  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "ladder_v1.yaml"
YEAR = re.compile(r"20\d\d|\b\d{1,2}[/.]26\b")  # "2026", "t10/26", "10.26"


def filters(start, end, channels=None, grain="month", compare=(None, None)):
    return {"grain": grain, "period_start": start, "period_end": end, "compare_start": compare[0],
            "compare_end": compare[1], "channels": channels, "exclude_channels": None, "low_ratio": None}


READY = {
    "Q06": {"intent": "compare_period", "domains": ["marketing"], "metrics": ["ad_spend"],
            "filters": filters("2026-11-01", "2026-12-01", ["facebook"], compare=("2026-10-01", "2026-11-01"))},
    "Q13": {"intent": "query_metric", "domains": ["sales"], "metrics": ["reconciled_revenue"],
            "filters": filters("2026-10-01", "2026-11-01"), "metric_scope": "total"},
    "Q25": {"intent": "query_metric", "domains": ["sales"], "metrics": ["reconciled_revenue"],
            "filters": filters("2026-10-01", "2026-11-01"), "metric_scope": "campaign"},
    "Q26": {"intent": "UC03", "domains": ["marketing", "sales"], "metrics": ["reported_roas", "reconciled_roas"],
            "filters": filters("2026-11-01", "2026-12-01")},
}
# Closest reading the LLM can give today (echo mode returns it); the wanted plan is beyond the template pool.
BEYOND_TEMPLATE = {
    "Q01": ("group_by_channel", {"intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
                                 "filters": filters("2026-10-01", "2026-11-01"), "metric_scope": "campaign"}),
}
WEEKS = [(date(2026, 9, 7) + timedelta(weeks=i), date(2026, 9, 14) + timedelta(weeks=i)) for i in range(12)]  # W37 to W48
READY["Q10"] = {"intent": "trend_analysis", "domains": ["marketing"], "metrics": ["ad_spend"],
                "filters": filters("2026-09-07", "2026-11-30", ["google"], grain="week"),
                "trend_periods": [[start.isoformat(), end.isoformat()] for start, end in WEEKS]}
ASKED_RANGE = {"Q10": AskedRange(start="2026-08-01", end="2026-12-01", grain="week", periods=17, kept=12)}


def build() -> str:
    questions = yaml.safe_load((HERE / "questions_v1.yaml").read_text(encoding="utf-8"))
    labels = {item["id"]: item for item in yaml.safe_load((HERE / "labels_v1.yaml").read_text(encoding="utf-8"))["intents"]}
    ready_ids = {qid for qid, item in labels.items() if item["expect"] == "ready"}
    assert ready_ids == set(READY) | set(BEYOND_TEMPLATE), f"ready labels {sorted(ready_ids)} need an analysis here"
    builder = LlmPlanner(None)
    expectations, cases = {}, []
    for intent in questions["intents"]:
        qid, label = intent["id"], labels[intent["id"]]
        if qid in READY:
            analysis = {"status": "ready", "suggestions": [], **READY[qid]}
            reading = PlannerAnalysis.model_validate_json(json.dumps(analysis)).with_asked_range(ASKED_RANGE.get(qid))
            built = builder._build(reading, 1)
            assert built.plan is not None, (qid, built)
            expectations[f"HL_E_{qid}"] = {"analysis": analysis, "plan": plan_snapshot(built.plan, built.bindings)}
        elif qid in BEYOND_TEMPLATE:
            missing, reading = BEYOND_TEMPLATE[qid]
            analysis = {"status": "ready", "suggestions": [], **reading}
            PlannerAnalysis.model_validate_json(json.dumps(analysis))
            expectations[f"HL_E_{qid}"] = {"analysis": analysis, "plan": {"beyond_template": missing}}
        for q in intent["questions"]:
            status, derived = label["expect"], None
            if status == "ready" and not YEAR.search(q["text"]):
                status, derived = "needs_clarification", "missing_year"
            case = {"id": f"HL_{qid}_{q['level']}", "split": "held_out", "family": f"HL_{qid}",
                    "category": intent["group"], "style": q["level"], "source_id": qid, "author": q["source"],
                    "ticket": {"question": q["text"]}, "expected_status": status,
                    "label_reason": label["reason"]}
            if derived:
                case["derived"] = derived
            if qid in BEYOND_TEMPLATE:
                case["beyond_template"] = BEYOND_TEMPLATE[qid][0]
            if status == "ready":
                case["expectation"] = f"HL_E_{qid}"
            cases.append(case)
    data = {"version": 1, "dataset_id": "HL_v1", "authored_on": "2026-12-21",
            "review_status": "labels_v1 (Q01 Q10 Q13 Q31 reviewed by Khuê, rest Claude draft)",
            "label_basis": "eval/human_ladder/labels_v1.yaml via build_dataset.py; missing year on a ready intent → "
                           "needs_clarification; beyond_template cases carry a sentinel plan (always FAIL today).",
            "expectations": expectations, "cases": cases}
    return ("# Human ladder: evaluation-only. Never index these questions/labels in RAG or tune prompts on them.\n"
            "# GENERATED by eval/human_ladder/build_dataset.py, do not edit by hand.\n"
            + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--check", action="store_true", help="exit 1 if ladder_v1.yaml differs from a fresh build")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    text = build()
    if args.check:
        fresh = OUT.exists() and OUT.read_text(encoding="utf-8") == text
        print("ladder_v1.yaml fresh" if fresh else "ladder_v1.yaml STALE: python eval/human_ladder/build_dataset.py")
        return 0 if fresh else 1
    OUT.write_text(text, encoding="utf-8", newline="\n")
    data = yaml.safe_load(text)
    counts = {s: sum(c["expected_status"] == s for c in data["cases"]) for s in ("ready", "needs_clarification", "unsupported")}
    derived = sum("derived" in c for c in data["cases"])
    print(f"wrote {OUT.relative_to(ROOT).as_posix()} cases={len(data['cases'])} {counts} missing_year={derived}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
