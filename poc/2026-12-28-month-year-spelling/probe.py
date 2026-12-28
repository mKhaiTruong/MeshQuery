"""How many ways of writing "tháng 10 năm 2026" does the code read? No LLM, $0, ~5 s.

    python probe.py            → clear spellings that are not read as exactly 10/2026, and traps that are read as a month + year they do not say
"""

import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from src.agents.planner_models import PlannerTicket  # noqa: E402
from src.agents.planner_patterns import _expand_short_years  # noqa: E402
from src.agents.planner_periods import ticket_periods  # noqa: E402
from src.agents.question_aliases import normalize_question  # noqa: E402

HEADS = ["tháng 10", "Tháng 10", "thang 10", "tháng10", "t10", "T10", "thg 10", "th10", "T.10"]
JOINTS = ["/", " / ", "/ ", " /", "-", " - ", "- ", " -", "–", " – ", " — ", ".", " . ", ". ", ",", ", ", " , ", " ", "  ", " năm ", " nam ", ", năm ", " của năm ", " cua nam ", " (", "_", "\\", " | ", ":", " : "]
CLEAR = [f"{head}{joint}{year}{')' if '(' in joint else ''}" for head, joint, year in itertools.product(HEADS, JOINTS, ["2026"])]
CLEAR += [f"{head}{joint}26" for head, joint in itertools.product(["tháng 10", "thang 10", "t10"], ["/", " / ", "-", " - ", ".", " năm ", " nam "])]
AROUND = ["chi phí quảng cáo {}", "{} chi phí quảng cáo bao nhiêu", "chi phí quảng cáo {}?"]
# text → the months it may be read as; None = it must not be read as one month with a year
TRAPS = {
    "chi phí tháng 10 - 20 triệu": None, "chiến dịch chi trên 10 - 2026 triệu": None, "tháng 10 - 26 triệu thì sao": None, "tháng 10, 2026 đơn": None, "tháng 10 - 2026 đơn hàng": None, "t10 - 2030 triệu": None,
    "chi phí t9 - t10": None, "chi phí tháng 8 - 11": None, "chi phí tháng 8-11/2026": "08..11", "chi phí tháng 8 - 11/2026": "08..11", "chi phí tháng 8 - tháng 10/2026": "08..10",
    "chi phí 10 - 2026": None, "chi phí tháng 10 và cả năm 2026": None, "tháng 10 - 26/11/2026": None, "tháng 10. 2026 là năm khó khăn": "10",
}
# other shapes → (start, end) of every period read
SHAPES = {
    "roas báo cáo quý 4 - 2026": ["2026-10-01..2027-01-01"], "roas báo cáo quý 4, 2026": ["2026-10-01..2027-01-01"], "chi phí q4 (2026)": ["2026-10-01..2027-01-01"],
    "chi phí tuần 41 - 2026": ["2026-10-05..2026-10-12"], "chi phí tuần 41, 2026": ["2026-10-05..2026-10-12"],
    "chi phí từ tháng 8 đến tháng 10, 2026": ["2026-08-01..2026-11-01"], "chi phí từ tháng 8 - 2026 đến tháng 10 - 2026": ["2026-08-01..2026-11-01"],
    "so sánh chi phí tháng 9 - 2026 với tháng 10 - 2026": ["2026-09-01..2026-10-01", "2026-10-01..2026-11-01"], "chi phí tháng 9, 10, 2026": ["2026-09-01..2026-10-01", "2026-10-01..2026-11-01"],
    "chi phí tháng 10 - 2026, trừ facebook": ["2026-10-01..2026-11-01"], "chi phí tháng 10 - 2026 - facebook": ["2026-10-01..2026-11-01"],
    "chiến dịch chi hơn 200 triệu tháng 10 - 2026": ["2026-10-01..2026-11-01"], "tháng 10 - 2026 chiến dịch nào tốn nhất": [],
    "chi phí 15 tháng 10 - 26 tháng 11": [], "chi phí tháng 10 - 2026 và tháng 11 - 2026": ["2026-10-01..2026-11-01", "2026-11-01..2026-12-01"],
}


def read(text: str) -> tuple:
    said = _expand_short_years(normalize_question(text))
    try:
        periods, partial, ranges, _ = ticket_periods(PlannerTicket(question=said), comparing=False)
    except (ValueError, OverflowError) as exc:
        return said, f"lỗi {exc}"
    return said, [tuple(map(str, period)) for period in periods], partial, ranges


def right(result: tuple) -> bool:
    return len(result) == 4 and [period[-2:] for period in result[1]] == [("2026-10-01", "2026-11-01")] and not result[2]


if __name__ == "__main__":
    missed = {}
    for spelling in CLEAR:
        wrong = [result for around in AROUND if not right(result := read(around.format(spelling)))]
        if wrong:
            missed[spelling] = wrong[0]
    print(f"đọc đúng {len(CLEAR) - len(missed)}/{len(CLEAR)} cách viết")
    if "-v" in sys.argv:
        for spelling, result in missed.items():
            print(f"  {spelling!r:28} {result}")
    else:
        print("  chưa đọc được:", " · ".join(repr(spelling) for spelling in missed))
    print("bẫy:")
    for text, want in TRAPS.items():
        print(f"  {text!r:45} mong {want}: {read(text)}")
    good = 0
    for text, want in SHAPES.items():
        result = read(text)
        got = sorted("..".join(period[-2:]) for period in result[1]) if len(result) == 4 else result[1]
        good += got == want
        if got != want:
            print("  KHÁC", repr(text), "mong", want, "→", result)
    print(f"dạng khác {good}/{len(SHAPES)}")
