"""Normalizer step: a channel taken back from a two-channel comparison → "chỉ <the other>" (HO1 K77).

"FB vs EMail, à thôi bo 3 email đi, tôi cần mỗi cái kia thôi. đưa chi phí t10.2026": the user names two
channels, then drops one ("à thôi bỏ Email"). No channel clause could be read, so the app proposed
"chỉ Facebook, không tính Email" instead of answering. Written as "chỉ Facebook", the include clause is
explicit and the usual channel checks apply. "bo 3" = "bỏ" typed with the VNI tone key.
"""

import re
from collections.abc import Iterable

_JOIN = r"(?:vs\.?|và|với|or|hay)"
_DROP = r"(?:à\s+|thôi\s+|à\s+thôi\s+|mà\s+thôi\s+)(?:bỏ|bo(?:\s?[1-5])?|khỏi|không\s+cần)\s+(?:kênh\s+)?"


def retract_channel(text: str, display_names: Iterable[str]) -> str:
    """Rewrite "<A> vs <B>, à thôi bỏ <B> đi" as "chỉ <A>" (or "chỉ <B>" when A is dropped).

    Args:
        text: Question after the channel aliases were turned into display names ("Facebook").
        display_names: Channel display names, e.g. ``["Google", "Facebook", "TikTok", "Email"]``.

    Returns:
        e.g. "chỉ Facebook, tôi cần mỗi cái kia thôi. …"; unchanged without such a retraction.
    """
    names = "|".join(re.escape(name) for name in display_names)
    pattern = re.compile(
        rf"(?<!\w)(?P<a>{names})\s+{_JOIN}\s+(?P<b>{names})\s*,?\s*{_DROP}(?P<drop>{names})(?!\w)(?:\s+đi(?!\w))?",
        re.IGNORECASE,
    )

    def replace(match: re.Match[str]) -> str:
        a, b, drop = (match[key].casefold() for key in ("a", "b", "drop"))
        if a == b or drop not in {a, b}:
            return match[0]
        return f"chỉ {match['a'] if drop == b else match['b']}"

    return pattern.sub(replace, text)
