""" "tuần trước", "3 tháng gần nhất", "last quarter": which dates the words mean, as buttons the Manager confirms.

Never decided silently: the first button is the period the words name, counted from the data snapshot (``as_of_date``, like
"năm nay"), and the Manager presses it. Before (2026-12-27) "tuần trước" was answered with month buttons, so a week question ended
as a month report, and "3 tháng gần nhất" with one month, which a trend cannot use.
"""

import re
from collections.abc import Callable
from datetime import date, timedelta

from src.agents.planner_patterns import _strip_accents

_UNITS = {"tuan": "tuần", "week": "tuần", "thang": "tháng", "month": "tháng", "quy": "quý", "quarter": "quý"}
_NUMBERS = {"hai": 2, "ba": 3, "bon": 4, "two": 2, "three": 3, "four": 4}
_COUNT = rf"(?P<count>\d{{1,2}}|{'|'.join(_NUMBERS)})"
# Chạy trên bản bỏ dấu. "so với tháng trước" là kỳ đối chiếu, "2 tháng trước" có thể là 1 tháng hoặc cả 2: không nhận.
_ONE = re.compile(
    r"(?<!\w)(?<!voi )(?<!vs )(?<!\d )(?:(?P<unit>tuan|thang|quy)\s+(?:truoc|(?:vua\s+)?(?:roi|qua))(?P<again>\s+nua)?|(?:last|previous)\s+(?P<english>week|month|quarter))(?!\w)"
)
_SPAN = re.compile(
    rf"(?<!\w)(?<!top )(?:{_COUNT}\s+(?P<unit>tuan|thang|quy)\s+(?:gan\s+(?:nhat|day)|(?:vua\s+)?qua|vua\s+roi)|(?:last|past)\s+{_COUNT.replace('count', 'number')}\s+(?P<english>week|month|quarter)s)(?!\w)"
)
_OTHERS = 2  # nút phụ: 2 kỳ liền trước đó, cùng đơn vị


def _start(unit: str, day: date) -> date:
    """First day of the week / month / quarter that holds ``day``."""
    if unit == "tuần":
        return day - timedelta(days=day.weekday())
    return day.replace(day=1, month=day.month if unit == "tháng" else (day.month - 1) // 3 * 3 + 1)


def _back(unit: str, start: date, count: int) -> date:
    """``count`` units before the one starting on ``start``."""
    for _ in range(count):
        start = _start(unit, start - timedelta(days=1))
    return start


def _name(unit: str, start: date) -> str:
    if unit == "tuần":
        return "tuần {1}/{0}".format(*start.isocalendar())
    return f"{unit} {start.month if unit == 'tháng' else start.month // 3 + 1}/{start.year}"


def relative_period_buttons(question: str, as_of: date, covers: Callable[[date, date], bool]) -> list[str]:
    """Buttons for the relative period the question names, the period it means first; ``[]`` when there is none the data holds.

    Args:
        question: Ticket question; only its first line is read, later lines are answers.
        as_of: Data snapshot date. "Tuần trước" is the whole week before the one holding it.
        covers: Whether the data holds every day of ``[start, end)``.

    Example (as of 2026-12-05): "chi phí tuần trước" → ``["Tuần 48/2026", "Tuần 47/2026", "Tuần 46/2026"]``;
    "xu hướng 3 tháng gần nhất" → ``["Tháng 9/2026 đến tháng 11/2026"]``.
    """
    line = _strip_accents(question.split("\n", 1)[0]).casefold()

    def held(unit: str, first: date, last: date) -> bool:
        return covers(first, _next(unit, last))

    if span := _SPAN.search(line):
        unit, told = _UNITS[span["unit"] or span["english"]], span["count"] or span["number"]
        count = _NUMBERS.get(told) or int(told)
        now = _start(unit, as_of)
        first, last = _back(unit, now, count), _back(unit, now, 1)
        if not 2 <= count <= 12 or not held(unit, first, last):
            return []
        text = f"{_name(unit, first)} đến {_name(unit, last)}"
        return [text[0].upper() + text[1:]]
    if one := _ONE.search(line):
        unit = _UNITS[one["unit"] or one["english"]]
        meant = _back(unit, _start(unit, as_of), 2 if one["again"] else 1)
        if not held(unit, meant, meant):
            return []
        others = [start for start in (_back(unit, _start(unit, as_of), n) for n in range(1, 5)) if start != meant and held(unit, start, start)]
        return [name[0].upper() + name[1:] for name in (_name(unit, start) for start in [meant, *others[:_OTHERS]])]
    return []


def without_relative_span(text: str) -> str:
    """Drop "2 tháng gần đây", "last 3 weeks" from ``text``, for a question whose dates were already answered below it."""
    if span := _SPAN.search(_strip_accents(text).casefold()):
        return f"{text[:span.start()]} {text[span.end():]}"
    return text


def _next(unit: str, start: date) -> date:
    """First day after the unit starting on ``start``."""
    return _start(unit, start + timedelta(days={"tuần": 7, "tháng": 31, "quý": 92}[unit]))
