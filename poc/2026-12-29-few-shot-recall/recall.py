"""Do the examples shown to the Planner include one of the right kind? ($0, recorded embeddings only)

    .venv/Scripts/python.exe poc/2026-12-29-few-shot-recall/recall.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.stdout.reconfigure(encoding="utf-8")
os.environ |= {"PLANNER_RAG_EMBED_CACHE_DIR": str(ROOT / "eval" / ".embed_cache"), "LLM_CACHE": "replay", "LLM_KILL_SWITCH": "0"}  # replay: a question without a recorded vector fails at once, nothing is paid

import yaml  # noqa: E402

SETS = {
    "ar12": "eval/ar12/planner_unseen_v2.yaml", "ho1": "eval/ho1/ho1_v1.yaml", "weeks": "eval/weeks/weeks_v1.yaml", "channels": "eval/channels/channels_v1.yaml",
    "channels2": "eval/channels/channels_v2.yaml", "spending": "eval/spending/spending_v1.yaml", "campaigns": "eval/campaigns/campaigns_v1.yaml",
    "ladder": "eval/human_ladder/ladder_v1.yaml",
}
FIRST_RUN = "eval/human_ladder/results/live_ee29e1b_full.json"


async def main() -> None:
    from src.agents import planner
    from src.agents.question_aliases import normalize_question

    retriever = planner._default_retriever()
    k, cap, top = planner._RAG_EXAMPLES_K, planner._rag_max_per_group(), planner._rag_non_ready_top_only()
    bank = Counter(example.group[0] for example in retriever._examples if example.group[1] == "ready")
    print(f"k={k}, at most {cap} per group, not-ready only on top={top} · bank: {dict(bank)}")
    first = {case["id"]: case["verdict"] for case in json.loads((ROOT / FIRST_RUN).read_text("utf-8"))["cases"]}
    for name, path in SETS.items():
        data = yaml.safe_load((ROOT / path).read_text("utf-8"))
        right, wrong, unrecorded = [], [], 0
        for case in data["cases"]:
            expected = data["expectations"].get(case.get("expectation"), {}).get("analysis") or {}
            if expected.get("status") != "ready":
                continue
            ticket = case["ticket"]
            try:
                found = await retriever.search(normalize_question(ticket["question"]), k=k, max_per_group=cap, non_ready_top_only=top)
            except Exception:  # noqa: BLE001 - no recorded vector, and the network is off
                unrecorded += 1
                continue
            (right if expected["intent"] in [example.group[0] for example in found] else wrong).append((case["id"], expected["intent"], ticket["question"]))
        total = len(right) + len(wrong)
        no_such = sum(intent not in bank for _, intent, _ in wrong)  # nothing of this kind in the bank: no search could find it
        print(f"{name}: {total} questions with a plan, right kind shown {len(right)}, missing {len(wrong)} ({len(wrong) / max(1, total):.0%}), of which the bank has none of that kind {no_such}, no vector {unrecorded}")
        if name == "ladder":
            for label, group in (("right kind shown", right), ("missing", wrong)):
                passed = sum(first.get(case_id) == "PASS" for case_id, *_ in group)
                print(f"    first run · {label}: PASS {passed}/{len(group)}")
        for case_id, intent, question in wrong[:12]:
            print(f"    {case_id} {intent} · {first.get(case_id, '') if name == 'ladder' else ''} · {'(held-out)' if name == 'ladder' else question[:90]}")


if __name__ == "__main__":
    os.environ |= {"OPENAI_API_KEY": "fake", "OPENROUTER_API_KEY": "fake"}
    asyncio.run(main())
