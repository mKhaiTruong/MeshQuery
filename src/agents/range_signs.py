"""Planner: "t9 - t10", "t9 > t10" may mean from September to October, or September against October → ask (Khuê 2026-12-27).

"->", "→" and "đến" are a range and never reach this file (``question_aliases``). A dash is asked about only when no other word
settles it: "gộp t8–t11/2026", "trend … t8-t11/26" stay a range. ">" is a comparison as often as an arrow, so it is asked about
unless a word says how to read the periods. The answer is written into the question: "chi phí t9 > t10/2026" +
"So sánh tháng 9 với tháng 10/2026" → "chi phí t9 so với t10/2026". Subtracting is a comparison: its report shows the change.
"""

import re
from collections.abc import Callable

from src.agents.planner_patterns import _strip_accents
from src.agents.planner_periods import only_names_a_range, speaks_of_a_series

_PERIOD = r"(?:t|q|w|(?:tháng|thang|tuần|tuan|quý|quy)\s*)(?:1[0-2]|[1-4]\d|5[0-3]|0?[1-9])(?!\d)(?:\s*/\s*\d{2,4}|\s+20[23]\d)?"
_SIGN = re.compile(rf"(?<!\w){_PERIOD}(?P<sign>\s*(?:-|–|—|>)\s*)(?={_PERIOD}(?!\w))", re.IGNORECASE)
_READ = r"(?:tháng|tuần|quý|t|q)\s*\d{1,2}(?:/\d{4})?(?!\w)"  # kỳ trong câu đã chuẩn hoá
_READ_RANGE = re.compile(rf"(?<!\w)(?P<first>{_READ}) đến (?={_READ})", re.IGNORECASE)
_UNSETTLED = re.compile(rf"(?<!\w)(?P<first>{_READ}) > (?P<last>{_READ})", re.IGNORECASE)  # " > " = còn chờ Manager chọn nghĩa
# Câu trả lời: nút, hoặc chữ tự gõ. Đọc trên bản bỏ dấu; so sánh xét trước vì "so tháng 9 với tháng 10" không có chữ "đến".
_AGAINST = re.compile(r"(?<!\w)(?:so(?:\s+(?:sanh|voi))?|vs|versus|compare|chenh(?:\s+lech)?|hieu\s+so|tru(?:\s+(?:nhau|di|thang|tuan|quy|t\d+)|\W*$))(?!\w)")  # "trừ Facebook" là bỏ kênh
_RANGE = re.compile(r"(?<!\w)(?:den|toi|khoang|lien\s+tuc|tung\s+(?:thang|tuan|quy)|range|from|to)(?!\w)")


def _answer(line: str) -> str | None:
    text = _strip_accents(line).casefold()
    return " so với " if _AGAINST.search(text) else " đến " if _RANGE.search(text) else None


def read_range_sign(text: str, rewrite: Callable[[str], str]) -> str:
    """Return ``rewrite(text)`` with the sign between two periods read, or kept as " > " when the Manager must say what it means.

    Args:
        text: Question as typed, its answers on the lines below.
        rewrite: ``normalize_question``; it must see "đến" / "so với", not the sign.
    """
    first, *answers = text.split("\n")
    found = _SIGN.search(first)
    if found is None:
        return rewrite(text)
    before, after = first[:found.start("sign")], first[found.end("sign"):]
    for index, line in enumerate(answers):
        if word := _answer(line):
            return rewrite("\n".join([before + word + after, *answers[:index], *answers[index + 1:]]))
    as_range = rewrite("\n".join([f"{before} đến {after}", *answers]))
    line, *rest = as_range.split("\n")
    typed_arrow = ">" in found["sign"]
    if not (only_names_a_range(line, any_metric=True) or (typed_arrow and not speaks_of_a_series(line))):
        return as_range if typed_arrow else rewrite(text)
    return "\n".join([_READ_RANGE.sub(r"\g<first> > ", line, count=1), *rest])


def range_sign_buttons(question: str) -> list[str]:
    """Return the two readings of an unsettled sign in a rewritten question, ``[]`` when there is none."""
    found = _UNSETTLED.search(question.split("\n", 1)[0])
    if found is None:
        return []
    first, last = (re.sub(r"^t\s*(?=\d)", "tháng ", found[name], flags=re.IGNORECASE) for name in ("first", "last"))
    return [f"Từ {first} đến {last}", f"So sánh {first} với {last}"]
