"""Run one Planner RAG configuration on the AR02 held-out split, N repeats (live OpenAI).

Usage (from repo root, raw JSON goes to a folder OUTSIDE the repo):
    python eval/run_planner_rag_4cfg.py --cfg C1 --enabled 0 --examples 0 --repeats 5 --out <dir>
    python eval/run_planner_rag_4cfg.py --report --out <dir>     # mean±sd of every cfg*.json in <dir>
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path
from statistics import mean, pstdev
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root, so `python eval/<this>.py` works

from eval.planner_runtime import override_rag_flags, runtime_snapshot  # noqa: E402
from eval.run_planner_rag import _checks  # noqa: E402
from eval.run_ticket_semantics import DATASET, load_cases, run_case, summarize  # noqa: E402
from src.agents.example_retriever import ExampleRetriever  # noqa: E402
from src.config import get_settings  # noqa: E402

_REPORT_METRICS = {
    "status": ("builder", "status_accuracy"),
    "intent": ("planner", "intent_accuracy"),
    "param": ("planner", "parameter_accuracy"),
    "metric": ("planner", "metric_accuracy"),
    "plan_exact": ("builder", "plan_exact_match"),
    "tech_fail": ("builder", "technical_failures"),
}


def _record_example_ids(seen: list[list[str]]):
    """Wrap ``ExampleRetriever.search`` so each call appends the retrieved example ids to ``seen``."""
    original_search = ExampleRetriever.search

    async def logged_search(self, *args, **kwargs):
        examples = await original_search(self, *args, **kwargs)
        seen.append([example.id for example in examples])
        return examples

    return patch.object(ExampleRetriever, "search", logged_search)


def run(cfg: str, enabled: str, examples: str, repeats: int, out_dir: Path) -> Path:
    """Run every held-out case ``repeats`` times with the given RAG flags and save the raw JSON.

    All passes share one event loop, so cached provider clients stay bound to a live loop.

    Args:
        cfg: Configuration name used in the output file name, e.g. ``"C1"``.
        enabled: Value for ``PLANNER_RAG_ENABLED`` (business-context RAG), ``"0"`` or ``"1"``.
        examples: Value for ``PLANNER_RAG_EXAMPLES`` (few-shot RAG), ``"0"`` or ``"1"``.
        repeats: Number of passes over the held-out split.
        out_dir: Folder for the raw JSON; keep it outside the repo.

    Returns:
        Path of the written ``cfg<cfg>.json``. Each pass holds ``summary`` (as in
        ``run_ticket_semantics.summarize``) and ``cases`` (one row per case, plus
        ``example_ids`` = retrieved few-shot ids and ``checks`` = per-field pass/fail).
    """
    flags = {"PLANNER_RAG_ENABLED": enabled, "PLANNER_RAG_EXAMPLES": examples}
    cases = [case for case in load_cases(DATASET) if case["split"] == "held_out"]
    seen: list[list[str]] = []

    async def all_passes() -> list[dict]:
        passes = []
        for i in range(repeats):
            rows = []
            for case in cases:
                seen.clear()
                row = await run_case(case, "live")
                row["example_ids"] = seen[-1] if seen else None
                row["checks"] = _checks(row)
                rows.append(row)
            passes.append({"summary": summarize(rows), "cases": rows})
            print(f"{cfg} pass {i + 1}/{repeats} done", flush=True)
        return passes

    with override_rag_flags(flags) as overrides, _record_example_ids(seen):
        snapshot = runtime_snapshot(flag_overrides=overrides)
        passes = asyncio.run(all_passes())
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"cfg{cfg}.json"
    result = {
        "cfg": cfg, "PLANNER_RAG_ENABLED": enabled, "PLANNER_RAG_EXAMPLES": examples, "split": "held_out",
        "repeats": repeats, "model": get_settings().model_classify, "passes": passes,
        "configuration_snapshot": snapshot,
    }
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    return out


def _metric(summary: dict, path: tuple[str, ...]) -> float | None:
    value = summary
    for key in path:
        value = value.get(key) if isinstance(value, dict) else None
    return value.get("rate") if isinstance(value, dict) else value


def report(out_dir: Path) -> None:
    """Print mean±sd per metric for every ``cfg*.json`` in ``out_dir`` (status = final status after Builder)."""
    print("cfg | ENABLED EXAMPLES | " + " | ".join(f"{name} (mean±sd)" for name in _REPORT_METRICS))
    for path in sorted(out_dir.glob("cfg*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        cells = []
        for key in _REPORT_METRICS.values():
            values = [v for v in (_metric(p["summary"], key) for p in data["passes"]) if isinstance(v, (int, float))]
            cells.append(f"{mean(values):.3f}±{pstdev(values):.3f}" if values else "n/a")
        print(f"{data['cfg']} | {data['PLANNER_RAG_ENABLED']} {data['PLANNER_RAG_EXAMPLES']} | " + " | ".join(cells))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path, required=True, help="Folder for raw cfg*.json (outside the repo)")
    parser.add_argument("--cfg", help="Configuration name, e.g. C1")
    parser.add_argument("--enabled", choices=("0", "1"), help="PLANNER_RAG_ENABLED (business-context RAG)")
    parser.add_argument("--examples", choices=("0", "1"), help="PLANNER_RAG_EXAMPLES (few-shot RAG)")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--report", action="store_true", help="Only summarize existing cfg*.json in --out")
    args = parser.parse_args()
    if args.report:
        report(args.out)
        return 0
    if args.cfg is None or args.enabled is None or args.examples is None:
        parser.error("--cfg, --enabled and --examples are required unless --report is given")
    if get_settings().planner_llm == "openai" and not get_settings().openai_api_key:
        parser.error("Live mode requires OPENAI_API_KEY")
    out = run(args.cfg, args.enabled, args.examples, args.repeats, args.out)
    print(f"Results: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
