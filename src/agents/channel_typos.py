"""Normalizer step: fix a misspelled channel name written right next to a period ("t10 fv", "t11 titokk").

HO1 K69 "t10 fv vs t11 titokk": the channel guard never saw two channels, so the split-period-channel
refusal did not fire and the LLM asked for a metric. Only a token touching a short period token
("t10", "q3", "tháng 10", "10/2026") is considered: there a channel is the expected word, so a near miss is
a typo, not another word. Matches: edit distance (with transposition) ≤ 1 to a name of 4–5 letters,
≤ 2 to a name of ≥ 6 letters; a 2-letter shorthand ("fb", "gg") only by one keyboard-neighbour key ("fv").
A token close to two different channels is left alone.
"""

import re
from collections.abc import Callable, Mapping

# Phím kề nhau trên bàn phím QWERTY (chỉ các chữ của "fb" / "gg").
_KEY_NEIGHBOURS = {"f": "drtgcv", "b": "vghn", "g": "ftyhbv"}
_PERIOD = r"(?:[tq]\d{1,2}(?:[./]\d{2,4})?|tháng\s+\d{1,2}(?:/\d{2,4})?|quý\s+\d(?:/\d{2,4})?|\d{1,2}/\d{4})"
_TOKEN = r"[a-z]{2,10}"
_WORD = re.compile(rf"(?<![\w/]){_TOKEN}(?![\w/])", re.IGNORECASE)
_PERIOD_AFTER = re.compile(rf"\s+{_PERIOD}(?![\w/])", re.IGNORECASE)  # "fv t10"
_PERIOD_BEFORE = re.compile(rf"(?<![\w/]){_PERIOD}\s+$", re.IGNORECASE)  # "t10 fv"


def _distance(a: str, b: str) -> int:
    """Optimal string alignment distance (Levenshtein + adjacent transposition)."""
    rows = [list(range(len(b) + 1))]
    for i, char_a in enumerate(a, 1):
        row = [i]
        for j, char_b in enumerate(b, 1):
            cost = min(rows[-1][j] + 1, row[j - 1] + 1, rows[-1][j - 1] + (char_a != char_b))
            if i > 1 and j > 1 and char_a == b[j - 2] and a[i - 2] == char_b:
                cost = min(cost, rows[-2][j - 2] + 1)
            row.append(cost)
        rows.append(row)
    return rows[-1][-1]


def _neighbour_typo(token: str, short: str) -> bool:
    diff = [(t, s) for t, s in zip(token, short, strict=True) if t != s]
    return len(diff) == 1 and diff[0][0] in _KEY_NEIGHBOURS.get(diff[0][1], "")


def _match(token: str, names: Mapping[str, str]) -> str | None:
    """Return the channel a typo ``token`` stands for, or None (exact names are left to the alias rules)."""
    word = token.casefold()
    if word in names:
        return None
    hits = set()
    for name, channel in names.items():
        if len(name) == 2:
            if len(word) == 2 and _neighbour_typo(word, name):
                hits.add(channel)
        elif len(name) >= 4 and len(word) >= 4:
            if _distance(word, name) <= (2 if len(name) >= 6 else 1):
                hits.add(channel)
    return hits.pop() if len(hits) == 1 else None


def fix_channel_typos(text: str, names: Mapping[str, str], display: Callable[[str], str]) -> str:
    """Replace a channel typo next to a period with the channel's display name.

    Args:
        text: Question after the alias rules, e.g. "t10 fv vs t11 titokk".
        names: Lower-case channel name or alias -> catalog channel, e.g. ``{"fb": "facebook"}``.
        display: Catalog channel -> display name.

    Returns:
        e.g. "t10 Facebook vs t11 TikTok"; unchanged when no token qualifies.
    """

    def replace(match: re.Match[str]) -> str:
        near = _PERIOD_AFTER.match(text, match.end()) or _PERIOD_BEFORE.search(text, 0, match.start())
        channel = _match(match[0], names) if near else None
        return display(channel) if channel else match[0]

    return _WORD.sub(replace, text)
