"""Offline ($0) trap set for "không bịa số": baseline verdict (share-form check only) vs + number check.

    python eval/gr06_numbers/run.py            # bảng tổng + từng câu sai
"""

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from eval.gr06_insights import CASES, replay_case  # noqa: E402
from src.models.schemas import InsightContent  # noqa: E402
from src.services.business_insights import _contradicts_verified_share, insight_verdict  # noqa: E402
from src.services.insight_numbers import unverified_numbers  # noqa: E402
from src.services.verified_claim_catalog import build_verified_claim_catalog  # noqa: E402

CASES_PATH = Path(__file__).with_name("cases.yaml")


def catalogs() -> dict:
    out = {}
    for intent, metrics, _ in CASES:
        plan, draft = replay_case(intent, metrics)
        out[intent.value] = build_verified_claim_catalog(plan, draft.evidence)
    return out


def evaluate() -> list[dict]:
    rows = []
    cats = catalogs()
    for intent, items in yaml.safe_load(CASES_PATH.read_text(encoding="utf-8")).items():
        catalog = cats[intent]
        refs = tuple(claim.claim_id for claim in catalog.claims)
        for item in items:
            insight = InsightContent(text=item["text"], claim_refs=refs[:1])
            rows.append({
                "intent": intent, "text": item["text"], "trap": item["label"] == "trap",
                "hard": item.get("hard", False), "collision": item.get("collision", False),
                "baseline": _contradicts_verified_share(item["text"], refs, catalog),
                "new": insight_verdict(insight, catalog) == "unsupported",
                "flagged": unverified_numbers(item["text"], catalog),
            })
    return rows


def summary(rows: list[dict], key: str) -> dict:
    traps = [r for r in rows if r["trap"]]
    trues = [r for r in rows if not r["trap"]]
    return {
        "caught": sum(r[key] for r in traps), "traps": len(traps),
        "blocked": sum(r[key] for r in trues), "trues": len(trues),
    }


def main() -> int:
    rows = evaluate()
    print("| | bắt số bịa | chặn nhầm câu đúng |\n|---|---|---|")
    for key in ("baseline", "new"):
        s = summary(rows, key)
        print(f"| {key} | {s['caught']}/{s['traps']} | {s['blocked']}/{s['trues']} |")
    print()
    for r in rows:
        if r["new"] != r["trap"]:
            tag = "MISS" if r["trap"] else "BLOCK"
            note = " (collision)" if r["collision"] else " (hard)" if r["hard"] else ""
            print(f"{tag}{note} [{r['intent']}] {r['text']}  flagged={r['flagged']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
