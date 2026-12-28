"""The typing slips Khuê really makes, as code: a language model types too cleanly to invent them.

Khuê types VNI. When two letters swap, the keyboard cannot join the accent keys and they show: "đối" = d o i 6 9 1 → "dio691",
"cần" → "cna62", "dịch" → "dcih5". Without accents only the swap shows: "roas" → "raos", "compare" → "cmopare".
About one line in four has a slip (21 of the 86 in eval/ho1/khue_raw.txt).
"""

import random
import re
import unicodedata

RATE = 21 / 86
_SHAPE = {"\u0302": "6", "\u031b": "7", "\u0306": "8"}  # ô ơ ă
_TONE = {"\u0301": "1", "\u0300": "2", "\u0309": "3", "\u0303": "4", "\u0323": "5"}  # sắc huyền hỏi ngã nặng


def _keys(word: str) -> tuple[str, str]:
    """ "đối" → ("doi", "691"): the letters, then the accent keys in the order they are pressed."""
    marks = unicodedata.normalize("NFD", word)
    letters = "".join("d" if c == "đ" else c for c in marks if not unicodedata.combining(c))
    digits = "".join(_SHAPE.get(c, "") for c in marks) + ("9" if "đ" in word else "") + "".join(_TONE.get(c, "") for c in marks)
    return letters, digits


def swap(word: str, rng: random.Random) -> str:
    letters, digits = _keys(word)
    spots = [i for i in range(len(letters) - 1) if letters[i] != letters[i + 1]]
    i = rng.choice(spots[1:] or spots)
    return letters[:i] + letters[i + 1] + letters[i] + letters[i + 2:] + digits


def _drop(word: str, rng: random.Random) -> str:
    i = rng.randrange(1, len(word))
    return word[:i] + word[i + 1:]


def _double(word: str, rng: random.Random) -> str:
    i = rng.randrange(1, len(word))
    return word[:i] + word[i] + word[i:]


def slip2(text: str, rng: random.Random) -> str:
    """Round 2: 12 % of the lines get a VNI slip on an accented word, another 12 % any other slip."""
    words, dice = list(re.finditer(r"[^\W\d_]{3,}", text)), rng.random()
    accented = [w for w in words if _keys(w[0])[1]]
    if dice < 0.12 and accented:
        hit, make = rng.choice(accented), swap
    elif 0.12 <= dice < 0.24 and words:
        hit, make = rng.choice(words), rng.choice([_drop, _double])
    else:
        return text
    return text[:hit.start()] + make(hit[0], rng) + text[hit.end():]


def slip(text: str, rng: random.Random) -> str:
    """Return ``text`` with one slip in about one line out of four, otherwise as it is."""
    words = [m for m in re.finditer(r"[^\W\d_]{3,}", text)]
    if rng.random() >= RATE or not words:
        return text
    hit = rng.choice(words)
    make = rng.choices([swap, _drop, _double], weights=[4, 1, 1])[0]
    return text[:hit.start()] + make(hit[0], rng) + text[hit.end():]
