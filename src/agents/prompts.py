"""Prompt loader: ``load_prompt(name)`` reads ``prompts/<name>`` once and caches it (``@lru_cache``).

Prompts live in ``prompts/*.md`` (external files, reviewable diff), not in Python strings.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

_PROMPTS_DIR = Path(__file__).resolve().parent.parent.parent / "prompts"


@lru_cache(maxsize=16)
def load_prompt(name: str) -> str:
    """Read a prompt file from ``prompts/``, cached after the first read.

    Args:
        name: File name inside ``prompts/``, e.g. ``"planner.md"``.

    Returns:
        The file text (UTF-8).

    Raises:
        FileNotFoundError: The file does not exist.
    """
    path = _PROMPTS_DIR / name
    if not path.exists():
        raise FileNotFoundError(f"Prompt file không tồn tại: {path}")
    return path.read_text(encoding="utf-8")
