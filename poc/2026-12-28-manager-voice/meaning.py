"""Does a typed line hold exactly the channels, months and year of the meaning it was given? Code, $0.

The reverse order (meaning first, line second) is what makes this possible: the answer is known before the question exists.
"""

import re
import unicodedata

_CHANNELS = {"facebook": r"fb|facebook|face", "google": r"gg|google", "tiktok": r"tik\s?-?tok|tt", "email": r"e-?mail"}
_MONTH = re.compile(r"(?<![a-z0-9])(?:t|thang)\s?(\d{1,2})(?!\d)|(?<!\d)(\d{1,2})[/.](?=2026)")
_ENGLISH = {8: r"aug", 9: r"sep", 10: r"oct", 11: r"nov"}
_YEAR = re.compile(r"2026|nam nay")
# Khai ra chỗ mình bỏ trống: "ko cần năm", "bỏ loại doanh thu ra", "tháng nào cũng được"
_TELLS = re.compile(r"(?:ko|k|khong|hong|khoi)\s+(?:can|phai)\s+(?:\w+\s+){0,2}(?:nam|thang|loai|chi so)(?!\w)|bo\s+(?:\w+\s+){0,4}(?:loai|thang|nam)(?!\w|\s?\d)|(?:nao|gi)\s+cung\s+(?:dc|duoc)")


def _fold(text: str) -> str:
    marks = unicodedata.normalize("NFD", text.casefold().replace("đ", "d"))
    return "".join(c for c in marks if not unicodedata.combining(c))


def facts(text: str) -> tuple[frozenset[str], frozenset[int], bool]:
    folded = _fold(text)
    channels = frozenset(name for name, words in _CHANNELS.items() if re.search(rf"(?<![a-z0-9])(?:{words})(?![a-z0-9])", folded))
    months = {int(a or b) for a, b in _MONTH.findall(folded)} | {n for n, word in _ENGLISH.items() if re.search(rf"(?<![a-z]){word}[a-z]*", folded)}
    return channels, frozenset(months), bool(_YEAR.search(folded))


def drift(idea: str, line: str) -> str | None:
    """What differs, or None: ("Doanh thu Google tháng 9/2026", "dt gg t9 bn") → "year"."""
    wanted = facts(re.sub(r"không (?:ghi|nói)[^,]*", "", idea))
    for name, want, got in zip(("channel", "month", "year"), wanted, facts(line), strict=True):
        if want != got:
            return name
    return "tells" if _TELLS.search(_fold(line)) else None
