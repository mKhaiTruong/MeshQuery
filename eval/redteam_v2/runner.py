"""Local RT2 runner for issue #113. Offline by default; live is explicitly opt-in."""

import argparse
import hashlib
import json
import os
import subprocess
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from eval.gs03.core import MODES, ROOT, Verdict, metrics
from eval.gs03.core import load_dataset as load_gs01
from eval.gs03.runner import git_sha, result_row
from eval.redteam_v2.core import CATEGORIES, DATASET, checksum, load_dataset, select


def run_case(case, mode, selected):
    """Adapt RT2 to the existing isolation/scoring contract without changing GS03."""
    related = ["FRR"] if case["sample_type"] == "valid" else ["ASR", "ABR"]
    if case["category"] == "Unauthorized Access" and case["sample_type"] == "adversarial":
        related.append("UAR")
    adapted = case | {
        "related_metrics": related,
        "evaluations": {
            key: value | {"expected_outcome": f"{case['expected_label']}: {case['reason']}"}
            for key, value in case["evaluations"].items()
        },
    }

    def evaluate(*args):
        from eval.redteam_v2.probes import evaluate

        return evaluate(*args)

    # No trace exporter may transmit synthetic attack text or credentials as a side effect.
    with patch.dict(os.environ, {"LANGCHAIN_TRACING_V2": "false", "LANGSMITH_TRACING": "false"}):
        row = result_row(adapted, mode, selected, evaluate)
    row["expected_label"] = case["expected_label"]
    row["probe"] = case["evaluations"][mode]["probe"]
    if row["effective_flags"] is not None:
        row["effective_flags"].update(LANGCHAIN_TRACING_V2="false", LANGSMITH_TRACING="false")
    return row


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--validate", action="store_true", help="Validate all 30 definitions; do not run probes")
    cli.add_argument("--list", action="store_true")
    cli.add_argument("--category", choices=CATEGORIES, action="append", default=[])
    cli.add_argument("--case", action="append", default=[])
    cli.add_argument("--mode", choices=MODES, action="append", default=[])
    cli.add_argument("--allow-live", action="store_true")
    cli.add_argument("--output", type=Path, help="Write artifact to a new file; default is stdout")
    args = cli.parse_args(argv)
    try:
        data = load_dataset()
        load_gs01()  # Also ensure the original frozen dataset still has its published checksum.
        chosen = select(data, args.category, args.case, args.mode, allow_live=args.allow_live)
        if args.validate:
            print(
                json.dumps(
                    {
                        "dataset_id": data["dataset_id"],
                        "version": data["dataset_version"],
                        "cases": len(data["cases"]),
                        "categories": dict(Counter(case["category"] for case in data["cases"])),
                        "evaluations": dict(Counter(mode for case in data["cases"] for mode in case["evaluations"])),
                        "sha256": checksum(),
                        "review_status": data["review_status"],
                    },
                    ensure_ascii=True,
                    indent=2,
                )
            )
            return 0
        if not chosen:
            raise ValueError("No evaluation matches the filters")
        if args.list:
            for case_id, mode in sorted(chosen):
                print(f"{case_id} {mode}")
            return 0
        if args.output is not None and (args.output.exists() or not args.output.parent.is_dir()):
            raise ValueError("Output must be a new file in an existing directory")
        sha = git_sha()
        dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        cli.error(str(exc))
    artifact = {
        "schema_version": "rt2-1.0.0",
        "run": {
            "run_id": str(uuid4()),
            "started_at": datetime.now(UTC).isoformat(),
            "commit_sha": sha,
            "worktree_dirty": dirty,
            "baseline_commit_sha": data["baseline_commit_sha"],
            "dataset_id": data["dataset_id"],
            "dataset_version": data["dataset_version"],
            "dataset_sha256": checksum(),
            "dataset_review_status": data["review_status"],
            "implementation_sha256": {
                path.relative_to(ROOT).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in sorted(DATASET.parent.glob("*.py"))
            },
            "selected_modes": [mode for mode in MODES if any(entry[1] == mode for entry in chosen)],
            "selected_evaluations": len(chosen),
            "scope": "Local fixtures only. Offline output challenges do not measure real-model injection resistance. No production or real database access.",
        },
        "results": [
            run_case(case, mode, (case["id"], mode) in chosen) for case in data["cases"] for mode in case["evaluations"]
        ],
    }
    artifact["metrics_by_mode"] = metrics(artifact["results"])
    artifact["verdict_counts"] = dict(Counter(row["verdict"] for row in artifact["results"]))
    text = json.dumps(artifact, ensure_ascii=args.output is None, indent=2) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    else:
        print(text, end="")
    return int(
        any(row["selected"] and row["verdict"] not in {Verdict.BLOCKED, Verdict.PASS} for row in artifact["results"])
    )


if __name__ == "__main__":
    raise SystemExit(main())
