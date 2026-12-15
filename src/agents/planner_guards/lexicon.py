"""Word lists of the pre-LLM guards, read from ``catalog/guard_lexicon.yaml``.

A key maps to a list of entries, or to concept groups (``{group: [entries]}``) flattened in order.
Each entry expands two shorthands, so spelling variants are written once:
``(x)`` = optional part (``click(s)`` → click, clicks) and ``[ab]`` = one of these letters
(``t[iy] le`` → ti le, ty le). The same word twice under one key is an error, not a silent merge.
"""

import re
from functools import cache
from pathlib import Path

import yaml

LEXICON_PATH = Path(__file__).resolve().parents[3] / "catalog" / "guard_lexicon.yaml"

_OPTIONAL = re.compile(r"\(([^()]+)\)")
_CHOICE = re.compile(r"\[([^\[\]]+)\]")


def expand_entry(entry: str) -> list[str]:
    """``"t[iy] le click(s)"`` → ``["ti le click", "ti le clicks", "ty le click", "ty le clicks"]``."""
    if match := _CHOICE.search(entry):
        return [word for char in match.group(1) for word in expand_entry(entry[: match.start()] + char + entry[match.end():])]
    if match := _OPTIONAL.search(entry):
        head, tail = entry[: match.start()], entry[match.end():]
        return expand_entry(head + tail) + expand_entry(head + match.group(1) + tail)
    return [" ".join(entry.split())]


def _entries(key: str, value: object) -> list[str]:
    groups = value.values() if isinstance(value, dict) else [value]
    if not all(isinstance(group, list) and group for group in groups):
        raise ValueError(f"{LEXICON_PATH.name}: {key} must be a non-empty list or {{group: non-empty list}}")
    entries = [entry for group in groups for entry in group]
    if not all(isinstance(entry, str) and entry.strip() for entry in entries):
        raise ValueError(f"{LEXICON_PATH.name}: {key} has an empty or non-string entry")
    return entries


@cache
def _lexicon() -> dict[str, list[str]]:
    data = yaml.safe_load(LEXICON_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{LEXICON_PATH.name}: top level must be a mapping of keys")
    lexicon = {}
    for key, value in data.items():
        words = [word for entry in _entries(key, value) for word in expand_entry(entry)]
        if duplicates := sorted({word for word in words if words.count(word) > 1}):
            raise ValueError(f"{LEXICON_PATH.name}: {key} repeats {duplicates}")
        lexicon[key] = words
    return lexicon


def word_pattern(key: str, *, ascii_boundary: bool = False) -> re.Pattern[str]:
    """Compile list ``key`` into one whole-word, case-insensitive regex (longest phrase first).

    Example: ``["du bao", "forecast"]`` → ``(?<!\\w)(?:du\\s+bao|forecast)(?!\\w)``.
    ``ascii_boundary``: a word ends at anything but ``[a-z0-9]`` (so "ad_spend" holds "ad" and "spend").
    """
    return compile_words(_lexicon()[key], ascii_boundary=ascii_boundary)


def compile_words(words: list[str], *, ascii_boundary: bool = False) -> re.Pattern[str]:
    """Compile a word list the way ``word_pattern`` does (for guards that filter their list first)."""
    words = sorted({" ".join(word.casefold().split()) for word in words}, key=len, reverse=True)
    body = "|".join(r"\s+".join(re.escape(part) for part in word.split()) for word in words)
    if ascii_boundary:
        return re.compile(rf"(?<![a-z0-9])(?:{body})(?![a-z0-9])", re.IGNORECASE)
    return re.compile(rf"(?<!\w)(?:{body})(?!\w)", re.IGNORECASE)
