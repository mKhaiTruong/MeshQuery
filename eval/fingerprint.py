"""Run fingerprint: everything that decides what an eval run actually ran, so two reports can be diffed.

Why: 2026-12-15 a live smoke "regressed" only because ``.env`` switched RAG off; nothing in the result JSON showed
it except a 2-flag ``rag`` block. ``fingerprint()`` records every registry flag (value + where it came from), short
hashes of the prompts / catalog / few-shot bank / dataset, the models + provider host, and the git revision.
``config_diff_lines(baseline_report, new_report)`` turns two reports into the "⚙️ config diff" printed by
``act_eval.py compare``.

No secrets: ``secret`` flags record ``***`` (source still recorded), the provider URL keeps only its host.
"""

import hashlib
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from src.flags import flag, flag_source, registry

ROOT = Path(__file__).resolve().parents[1]
HASH_LEN = 12


def file_hash(path: Path) -> str | None:
    """sha256 of the file bytes, first 12 hex chars; None if the file is missing."""
    path = Path(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()[:HASH_LEN] if path.is_file() else None


def _rel(path: Path, root: Path) -> str:
    try:
        return Path(path).resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return Path(path).as_posix()


def flags_block() -> dict[str, dict]:
    """{name: {value, source}} for every registry flag; secret flags show ``***``."""
    out = {}
    for name, spec in registry().items():
        out[name] = {"value": "***" if spec.secret else flag(name), "source": flag_source(name)}
    return out


def hashes_block(dataset: str | Path | None = None, root: Path = ROOT) -> dict[str, str | None]:
    """Short hashes of prompts/*.md, catalog/*.yaml, the few-shot example bank and the eval dataset."""
    from src.agents.example_retriever import EXAMPLES_PATH

    files = sorted((root / "prompts").glob("*.md")) + sorted((root / "catalog").glob("*.yaml"))
    files.append(EXAMPLES_PATH)
    out = {_rel(f, root): file_hash(f) for f in files}
    if dataset:
        out[f"dataset:{_rel(Path(dataset), root)}"] = file_hash(Path(dataset))
    return out


def models_block() -> dict[str, str | None]:
    """Planner / cascade / embedding / junk-gate model names and the provider host (never a key)."""
    from src.config import get_settings

    settings = get_settings()
    base = settings.llm_base_url or ""
    return {
        "planner": "stub" if settings.planner_llm == "stub" else settings.model_classify,
        "cascade": flag("cascade_model") or None,
        "embedding": flag("embedding_model") or None,
        "junk_gate": flag("junk_model") or None,
        "llm_base_host": (urlparse(base).hostname or base) if base else "api.openai.com (default)",
    }


def _is_result_path(line: str) -> bool:
    path = line[3:].strip().strip('"').replace("\\", "/")
    return path.startswith("eval/") and "/results/" in path


def git_block(root: Path = ROOT) -> dict[str, object]:
    """HEAD sha + dirty (uncommitted changes outside eval/**/results/)."""
    def git(*args):
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, check=False).stdout

    status = [line for line in git("status", "--porcelain").splitlines() if line.strip()]
    return {"sha": git("rev-parse", "HEAD").strip() or None,
            "dirty": any(not _is_result_path(line) for line in status)}


def fingerprint(dataset: str | Path | None = None) -> dict:
    """JSON-able fingerprint of the current process: flags, file hashes, models, git."""
    return {"flags": flags_block(), "hashes": hashes_block(dataset), "models": models_block(), "git": git_block()}


def _diff(base: dict, new: dict) -> list[tuple[str, object, object]]:
    return [(k, base.get(k), new.get(k)) for k in sorted(set(base) | set(new)) if base.get(k) != new.get(k)]


def _show(value: object) -> str:
    return '""' if value == "" else str(value)


# Flags that cannot change what the Planner answers (cache location, observability, alert sink): a diff is ℹ️, not ⚠️.
NON_BEHAVIOUR_FLAGS = frozenset({"rag_embedding_cache_dir", "alert_discord_webhook",
                                 "tracing", "tracing_endpoint", "tracing_project"})


def config_diff_lines(baseline: dict, new: dict) -> list[str]:
    """Human lines describing how ``new``'s config differs from ``baseline``'s (two act_eval reports)."""
    fb, fn = baseline.get("fingerprint"), new.get("fingerprint")
    if not fb or not fn:
        lines = ["⚙️ config diff: " + ("baseline" if not fb else "new") +
                 " report has no fingerprint (old file) → comparing only the rag + cascade_model blocks"]
        diffs = _diff(baseline.get("rag") or {}, new.get("rag") or {})
        if baseline.get("cascade_model") != new.get("cascade_model"):
            diffs.append(("cascade_model", baseline.get("cascade_model"), new.get("cascade_model")))
        lines += [f"  ⚠️ {k}: {a} → {b}" for k, a, b in diffs] or ["  (rag + cascade_model identical)"]
        return lines
    lines = []
    for name, a, b in _diff(fb.get("flags", {}), fn.get("flags", {})):
        a, b = a or {}, b or {}
        # same value (only the source moved) or a non-behaviour flag → info only
        mark = "ℹ️" if a.get("value") == b.get("value") or name in NON_BEHAVIOUR_FLAGS else "⚠️"
        lines.append(f"  {mark} flag {name}: {_show(a.get('value'))} ({a.get('source')})"
                     f" → {_show(b.get('value'))} ({b.get('source')})")
    lines += [f"  ⚠️ hash {k}: {a} → {b}" for k, a, b in _diff(fb.get("hashes", {}), fn.get("hashes", {}))]
    lines += [f"  ⚠️ model {k}: {a} → {b}" for k, a, b in _diff(fb.get("models", {}), fn.get("models", {}))]
    gb, gn = fb.get("git", {}), fn.get("git", {})
    dirty = [f"  ⚠️ git dirty: {label}" for label, g in (("baseline", gb), ("new", gn)) if g.get("dirty")]
    if not lines:
        return ["⚙️ config: identical (except git sha)", *dirty]
    return ["⚙️ config diff (baseline → new):", *lines, *dirty]
