"""Word lists of the pre-LLM guards, read from ``catalog/guard_lexicon.yaml``."""

import re
from functools import cache
from pathlib import Path

import yaml

LEXICON_PATH = Path(__file__).resolve().parents[3] / "catalog" / "guard_lexicon.yaml"


@cache
def _lexicon() -> dict[str, list[str]]:
    data = yaml.safe_load(LEXICON_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not all(
        isinstance(words, list) and words and all(isinstance(word, str) and word.strip() for word in words)
        for words in data.values()
    ):
        raise ValueError(f"{LEXICON_PATH.name}: every key must map to a non-empty list of words")
    return data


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
