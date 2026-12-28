"""$0, no LLM: what the wall says on its own set, and whether it stops any question the other eval sets hold.

Usage: python poc/2026-12-28-blackwall/check_words.py [--set eval/blackwall/blackwall_v1.yaml]
"""

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from src.agents.planner_guards.blackwall import _warning, blackwall_issue, warned  # noqa: E402
from src.agents.planner_models import PlannerAnalysis  # noqa: E402
from src.models.schemas import PlannerStatus  # noqa: E402

logging.disable(logging.CRITICAL)


def questions(node: object):
    """Every string under a "q" / "question" / "input" key, however deep."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key in {"q", "question", "input"} and isinstance(value, str):
                yield value
            else:
                yield from questions(value)
    elif isinstance(node, list):
        for value in node:
            yield from questions(value)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", default="eval/blackwall/blackwall_v1.yaml", help="talk set to print line by line")
    args = parser.parse_args()
    refused = PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
    for group, cases in yaml.safe_load((ROOT / args.set).read_text(encoding="utf-8")).items():
        for case in cases:
            before = blackwall_issue(case["q"])
            said = (before or await warned(refused, case["q"])).unsupported_message
            print(f"{group:18}{'stops ' if before else 'words ' if said else '      '}{case['q'][:66]:67}{said or '-'}")
    seen: dict[str, str] = {}
    for path in sorted([*(ROOT / "eval").rglob("*.yaml"), *(ROOT / "eval").rglob("*.json"), *(ROOT / "eval").rglob("*.jsonl")]):
        if "blackwall" in path.parts or ".llm_cache" in path.parts or "results" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        try:
            data = [json.loads(x) for x in text.splitlines() if x.strip()] if path.suffix == ".jsonl" else (
                json.loads(text) if path.suffix == ".json" else yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)))
        except (ValueError, yaml.YAMLError):
            continue
        for question in questions(data):
            seen.setdefault(question, str(path.relative_to(ROOT / "eval")))
    print(f"\n{len(seen)} different questions in the other eval sets")
    for question, path in seen.items():
        if issue := blackwall_issue(question):
            print("STOPS", path, "|", question[:110].replace("\n", " ⏎ "), "|", issue.unsupported_message[:60])
        elif (after := _warning(question.split("\n", 1)[0])):
            print("words", path, "|", question[:110].replace("\n", " ⏎ "), "|", after.unsupported_message[:60])


asyncio.run(main())
