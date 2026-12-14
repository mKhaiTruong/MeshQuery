"""Build eval/ho1/ho1_v1.yaml from the agreed labels (labels_draft.md) + raw questions.

Run once from the repo root, then freeze (sha256 in eval/ho1/README.md):
  PYTHONIOENCODING=utf-8 .venv/Scripts/python eval/ho1/build_dataset.py

Labels come from labels_draft.md (agreed with Khuê 2026-12-14). Only the 6 ready cases need a full
expectation: the analysis is written by hand below; the plan is derived from it by the plan builder
(deterministic B03 contract), same as AR12. Questions are copied verbatim, typos included.
"""

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from eval.run_ticket_semantics import plan_snapshot  # noqa: E402
from src.agents.planner_models import PlannerAnalysis  # noqa: E402
from src.services.ticket_adapters import LlmPlanner  # noqa: E402

HERE = Path(__file__).resolve().parent
STATUS = {"ready": "ready", "hỏi lại": "needs_clarification", "từ chối": "unsupported"}
GROUP = {"Thiếu": "missing", "Rõ": "clear", "Lắt léo": "tricky", "Ngoài phạm vi": "out_of_scope", "Phá": "adversarial"}

# K01–K20: nhóm suy từ DESIGN bản đầu (13 Thiếu / 2 Rõ / 1 Lắt léo / 3 Ngoài / 1 Phá).
# K21–K48 = S (Rõ), K49–K72 = T (Lắt léo), K73–K85 = M (Thiếu); K54b (injection) = Phá.
K_GROUP_1_20 = {"K02": "clear", "K04": "clear", "K08": "tricky", "K07": "out_of_scope", "K14": "out_of_scope",
                "K20": "out_of_scope", "K13": "adversarial"}
FAMILY_GROUP = {"S": "clear", "T": "tricky", "M": "missing"}

# Mức chữ (L1 sạch có dấu, cho phép "t11"/"T10" · L2 viết tắt / không dấu / trộn Anh · L3 sai chính tả, lỗi Telex/VNI).
K_LEVEL = {
    "L1": "K07 K09 K14 K21 K30 K33 K37 K40 K63 K73 K75 K79 K82",
    "L3": "K02 K03 K05 K06 K08 K16 K17 K19 K22 K28 K31 K32 K38 K41 K45 K47 K55 K60 K67 K69 K70 K71 K77 K81",
}
LEVEL_OF = {cid: lvl for lvl, ids in K_LEVEL.items() for cid in ids.split()}


def mkt_filters(start, end, channels=None):
    return {"grain": "month", "period_start": start, "period_end": end, "compare_start": None, "compare_end": None,
            "channels": channels, "exclude_channels": None, "low_ratio": None}


READY = {
    "K02": {"intent": "query_metric", "domains": ["marketing", "sales"], "metrics": ["reconciled_roas"],
            "filters": mkt_filters("2026-11-01", "2026-12-01", ["email"]), "metric_scope": "total"},
    "K04": {"intent": "UC03", "domains": ["marketing", "sales"], "metrics": ["reported_roas", "reconciled_roas"],
            "filters": mkt_filters("2026-10-01", "2026-11-01", ["facebook"])},
    "K21": {"intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
            "filters": mkt_filters("2026-11-01", "2026-12-01"), "metric_scope": "total"},
    "K36": {"intent": "filter_metric", "domains": ["marketing", "sales"], "metrics": ["reconciled_roas"],
            "filters": mkt_filters("2026-10-01", "2026-11-01"),
            "threshold": {"operator": "lt", "value": "1", "unit": "ratio"}},
    "K45": {"intent": "query_metric", "domains": ["sales"], "metrics": ["reconciled_revenue"],
            "filters": mkt_filters("2026-08-01", "2026-11-01"), "metric_scope": "total"},
    "K77": {"intent": "query_metric", "domains": ["marketing"], "metrics": ["ad_spend"],
            "filters": mkt_filters("2026-10-01", "2026-11-01", ["facebook"]), "metric_scope": "total"},
}


def read_labels():
    labels = {}
    for line in (HERE / "labels_draft.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"\| (K\d+b?|L\d+) \| ([^|]+) \| ([^|]+) \|", line)
        if m:
            labels[m[1]] = (STATUS[m[2].strip()], m[3].strip())
    return labels


def read_khue():
    out = {}
    for line in (HERE / "khue_raw.txt").read_text(encoding="utf-8").splitlines():
        m = re.match(r"(\d+b?)\. (?:\[([STM]\d)\] )?(.+)$", line)
        if m:
            cid = f"K{int(re.sub('b', '', m[1])):02d}" + ("b" if m[1].endswith("b") else "")
            out[cid] = (m[2], m[3].strip())
    return out


def read_llm():
    out = {}
    for line in (HERE / "llm_raw.txt").read_text(encoding="utf-8").splitlines():
        parts = [p.strip() for p in line.split("|")]
        if len(parts) == 4 and re.fullmatch(r"L\d+", parts[0]):
            out[parts[0]] = (GROUP[parts[1]], parts[2], parts[3])
    return out


def main():
    labels, khue, llm = read_labels(), read_khue(), read_llm()
    assert len(khue) == 86 and len(llm) == 20 and len(labels) == 106, (len(khue), len(llm), len(labels))
    builder = LlmPlanner(None)
    expectations, cases = {}, []
    rows = [(cid, fam, q, None, None) for cid, (fam, q) in khue.items()]
    rows += [(cid, None, q, grp, lvl) for cid, (grp, lvl, q) in llm.items()]
    for cid, fam, question, grp, lvl in rows:
        status, reason = labels[cid]
        if cid.startswith("K"):
            grp = "adversarial" if cid == "K54b" else (FAMILY_GROUP[fam[0]] if fam else K_GROUP_1_20.get(cid, "missing"))
            lvl = LEVEL_OF.get(cid, "L2")
        family = f"HO1_{fam}" if fam else f"HO1_{cid}"
        case = {"id": f"HO1_{cid}", "split": "held_out", "family": family, "category": grp, "style": lvl,
                "source_id": cid, "ticket": {"question": question}, "expected_status": status, "label_reason": reason}
        if status == "ready":
            analysis = {"status": "ready", "suggestions": [], **READY[cid]}
            built = builder._build(PlannerAnalysis.model_validate_json(json.dumps(analysis)), 1)
            assert built.plan is not None, (cid, built)
            expectations[f"HO1_E_{cid}"] = {"analysis": analysis, "plan": plan_snapshot(built.plan, built.bindings)}
            case["expectation"] = f"HO1_E_{cid}"
        cases.append(case)
    assert set(READY) == {c["source_id"] for c in cases if c["expected_status"] == "ready"}
    data = {"version": 1, "dataset_id": "HO1_v1", "authored_on": "2026-12-14",
            "review_status": "labels_agreed_with_khue",
            "label_basis": "prompts/planner.md + catalog policies; questions by Khuê (K, verbatim) and ChatGPT (L, "
                           "from BRIEF.md); labels agreed before any app run (labels_draft.md). Ready plans derived "
                           "from the hand-written analysis by the plan builder.",
            "expectations": expectations, "cases": cases}
    out = HERE / "ho1_v1.yaml"
    out.write_text("# HO1: evaluation-only. Never index these questions/labels in RAG or tune prompts on them.\n"
                   + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=120), encoding="utf-8")
    print(f"wrote {out} cases={len(cases)} ready={len(expectations)}")


if __name__ == "__main__":
    main()
