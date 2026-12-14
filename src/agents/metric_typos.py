"""Normalizer step: any one-keystroke misspelling of "roas" → "ROAS" (HO1 K08 "so raos bc và roas ds t11").

"ROAS" has no look-alike word in this domain (Khuê 2026-12-14), so no context is required: a token at
edit distance ≤ 1 (with transposition) from "roas" — "raos", "rosa", "roass", "ros" — becomes "ROAS".
Runs before the alias rules, so "raos bc" → "ROAS bc" → "ROAS báo cáo".
"""

import re

from src.agents.channel_typos import _distance

_TOKEN = re.compile(r"(?<![\w/])[a-z]{3,5}(?![\w/])", re.IGNORECASE)


def fix_roas_typos(text: str) -> str:
    """Return ``text`` with every near-miss of "roas" spelled "ROAS"; an exact "roas" keeps its case."""

    def replace(match: re.Match[str]) -> str:
        word = match[0].casefold()
        return "ROAS" if word != "roas" and _distance(word, "roas") <= 1 else match[0]

    return _TOKEN.sub(replace, text)
