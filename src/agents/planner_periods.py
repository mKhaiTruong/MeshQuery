"""Planner: planner periods (split from planner.py, which re-exports it)."""

import logging
import re
from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

from src.agents.bare_periods import only_filler
from src.agents.capability_parameters import SHORTEST_SERIES, is_full_grain_period, trend_windows
from src.agents.channel_split import splits_by_channel, without_split_words
from src.agents.planner_channels import sales_channel_filter_issue
from src.agents.planner_metrics import (
    _metric_label_matches,
    _metric_text,
    _metric_vocabulary,
    _MetricVocabulary,
    _outside_single_metric,
)
from src.agents.planner_models import PlannerAnalysis, PlannerTicket
from src.agents.planner_patterns import (
    _DATE_TOKEN,
    _ENGLISH_MONTHS,
    _METRIC_REQUEST_WORDS,
    COMPARE_WORDS,
    PERIOD_TOKEN,
    WEEKLY,
    Period,
    _short_year,
    _strip_accents,
    folded_regex,
)
from src.agents.query_registry import (
    CHANNEL_ALIASES,
    METRIC_REGISTRY,
    Domain,
    PlannerIntent,
    as_of_date,
    data_coverage,
)
from src.agents.question_aliases import CHANNEL_DISPLAY
from src.agents.relative_periods import relative_period_buttons, without_relative_span
from src.models.report_context import AskedRange
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")


_HINT_TOKEN = re.compile(r"([0-9]{4})-(W[0-9]{2}|0[1-9]|1[0-2])", re.IGNORECASE)
PERIOD_ROLE = (
    r"(?P<role>kỳ\s+(?:gốc|đối\s+chiếu|tham\s+chiếu|chính|mục\s+tiêu)|mốc\s+đối\s+chiếu|baseline|base|target)"
)
_PERIOD_ROLE_PREFIX = re.compile(rf"\b{PERIOD_ROLE}\s*(?:(?:là|:|=)\s*)?(?:từ\s+)?$", re.IGNORECASE)
_PERIOD_ROLE_SUFFIX = re.compile(rf"^\s+(?:làm|là)\s+{PERIOD_ROLE}\b", re.IGNORECASE)
RATIO_TOKEN = re.compile(
    r"\b(?:low[_ ]ratio|ngưỡng|reconciled\s+roas|tiêu\s+chí\s+thấp|t[ỷỉ]\s+lệ\s+thấp)"
    r"\s*(?:thấp\s+hơn|dưới|bằng|là|[:=<])?\s*(\d+(?:[.,]\d+)?)\s*(%)?",
    re.IGNORECASE,
)
# Tháng thiếu năm mượn năm của tháng ngay sau nó: "tháng 8 và tháng 9 năm 2026", "T8 + T9/2026",
# "tháng 7, tháng 8/26", "tháng 8 so với tháng 9 năm 2026", "tháng 9 với tháng 10/2026" (AR12).
_SHARED_MONTH_YEAR = re.compile(
    r"\s*(?:và|so\s+với|với|\+|,)\s*(?:tháng\s+|t)\d{1,2}(?:\s*/\s*([0-9]{4}|[0-9]{2})|(?:\s+năm)?\s+([0-9]{4}))\b",
    re.IGNORECASE,
)
_ROMAN_QUARTERS = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
# "gộp / tổng / cộng dồn" trên nhiều tháng = một giá trị cộng dồn (query_metric), không phải so sánh hay chuỗi.
_CUMULATIVE_WORDS = re.compile(
    r"(?<!\w)(?:gộp|cộng\s+dồn|cộng\s+lại|tổng\s+cộng|tổng|lũy\s+kế|luỹ\s+kế|cả\s+quý"
    r"|chung\s+cho\s+cả|cả\s+giai\s+đoạn|cả\s+khoảng)(?!\w)|\+",
    re.IGNORECASE,
)
_PER_PERIOD_WORDS = re.compile(
    rf"(?<!\w)(?:{COMPARE_WORDS}|chênh|thay\s+đổi|biến\s+động|xu\s+hướng|tăng|giảm"
    r"|(?:theo|từng|mỗi|qua\s+các)\s+(?:từng\s+)?(?:tháng|tuần|kỳ))(?!\w)",
    re.IGNORECASE,
)
_SERIES_WORDS = re.compile(r"(?<!\w)(?:trend|dien\s+bien|theo\s+doi|weekly|monthly|cumulative\w*)(?!\w)", re.IGNORECASE)
_PER_PERIOD_WORDS_FOLDED = folded_regex(_PER_PERIOD_WORDS)  # "tang bao nhieu": người gõ không dấu
# "nửa đầu / nửa cuối / nửa / giữa / đầu / cuối tháng", "tuần đầu / cuối tháng", "<số> ngày đầu / cuối"
# (kể cả không dấu "10 ngay cuoi t9/26"): resolver vẫn trả cả tháng → phải hỏi lại, không báo cả tháng.
# "giữa tháng 8 và tháng 11/2026" là GIỮA HAI KỲ (so sánh), không phải nửa tháng 8 (AR12) → không tính là kỳ lẻ.
_PARTIAL_MONTH = re.compile(
    r"\b(?:(?:nửa(?:\s+(?:đầu|cuối))?|giữa(?!\s+tháng\s+\d{1,2}(?:\s*/\s*\d{2,4})?\s+(?:và|với)\s+(?:tháng\s+|t)\d)"
    r"|đầu|cuối|tuần\s+(?:đầu|cuối))\s+tháng"
    r"|\d+\s+(?:ngày|ngay)\s+(?:đầu|cuối|dau|cuoi))\b",
    re.IGNORECASE,
)
_TREND_MONTH_RANGE = re.compile(
    r"\btháng\s+(\d{1,2})\s+((?:cho\s+)?(?:đến|tới)(?:\s+hết)?)\s+(tháng\s+\d{1,2}/(\d{4}))\b", re.IGNORECASE,
)
_MONEY_METRICS = frozenset({"ad_spend", "attributed_revenue", "reconciled_revenue"})  # cộng dồn được; ROAS thì không
_RANGE_FILLER = _METRIC_REQUEST_WORDS | {*CHANNEL_ALIASES, *CHANNEL_ALIASES.values()} | frozenset(
    "từ tu của cua kênh kenh các cac tất tat cả ca toàn toan bộ bo và va ở bên ben trên tren được nhé nhe nha ạ a với".split()
)
_UNSETTLED_METRIC = re.compile(r"(?<!\w)(?:doanh\s+(?:thu|số)|revenue|roas|dt|cp)(?!\w)")
_SPEND_WORDS = re.compile(r"(?<!\w)(?:chi\s+ph[íi]|chi|tiêu(?:\s+tốn)?|tốn|ngốn)(?:\s+(?:hết|tiền))*(?!\w)")
# Chữ nối 2 đầu của một khoảng, đọc trên bản bỏ dấu: "đến", "tới hết", "cho đến", "den het", "-".
_RANGE_SEPARATOR = re.compile(r"\s*(?:(?:cho\s+)?(?:den|toi|to)(?:\s+het)?|[-–—])\s*", re.IGNORECASE)


def _calendar_window(year: int, kind: str, number: int) -> Period:
    if kind == "tuần":
        start = date.fromisocalendar(year, number, 1)
        return start, start + timedelta(days=7)
    if kind == "quý":
        if not 1 <= number <= 4:
            raise ValueError("invalid_quarter")
        month, length = (number - 1) * 3 + 1, 3
    elif kind == "năm":
        month, length = 1, 12
    else:
        month, length = number, 1
    start = date(year, month, 1)
    next_year, next_month = divmod(month - 1 + length, 12)
    return start, date(year + next_year, next_month + 1, 1)


def _full_year(text: str) -> int:
    """Return a 4-digit year; a 2-digit one ("26" in "Q3/26", "T9/26") means 20YY."""
    return 2000 + int(text) if len(text) == 2 else int(text)


def _iso_window(year: str, period: str) -> Period:
    period = period.upper()
    kind = "tuần" if period.startswith("W") else "tháng"
    return _calendar_window(int(year), kind, int(period.removeprefix("W")))


def _parse_date(token: str) -> date:
    if "/" in token:
        day, month, year = map(int, token.split("/"))
        return date(year, month, day)
    return date.fromisoformat(token)


TARGET_LABELS = frozenset({"kỳ chính", "kỳ mục tiêu", "target"})


def explicit_period_roles(question: str, match: re.Match[str]) -> set[str]:
    prefix = _PERIOD_ROLE_PREFIX.search(question[: match.start()])
    suffix = _PERIOD_ROLE_SUFFIX.match(question[match.end() :])
    labels = (" ".join(label["role"].casefold().split()) for label in (prefix, suffix) if label)
    return {"target" if label in TARGET_LABELS else "base" for label in labels}


def _repeated_period(kind: str, number: int, dated: list[Period]) -> Period | None:
    """Return the dated period that a bare "tuần 41" repeats in "tuần 41/2026 với tuần 40/2026, tuần 41 là kỳ chính".

    Only when the comparison already names its periods in one single year: with "tháng 10/2025 … tháng 9/2026, tháng 10"
    the bare month may be a third period, so the question is still asked back.
    """
    years = {start.isocalendar().year if kind == "tuần" else start.year for start, _ in dated}
    if len(set(dated)) < 2 or len(years) != 1:
        return None
    try:
        window = _calendar_window(years.pop(), kind, number)
    except ValueError:
        return None
    return window if window in dated else None


def ticket_periods(
    ticket: PlannerTicket, comparing: bool
) -> tuple[list[Period], list[tuple[str, int]], Period | None, dict[str, Period]]:
    periods: list[Period] = []
    date_ranges: list[Period] = []
    partial: list[tuple[str, int]] = []
    bare: list[tuple[str, int, set[str]]] = []
    roles: dict[str, Period] = {}
    hint_match = _HINT_TOKEN.fullmatch(ticket.period_hint or "")
    if ticket.period_hint and hint_match is None:
        raise ValueError("invalid_period_hint")
    hint = _iso_window(*hint_match.groups()) if hint_match else None
    for match in PERIOD_TOKEN.finditer(ticket.question):
        if match["date_range"]:
            start, last_day = map(_parse_date, re.findall(_DATE_TOKEN, match["date_range"]))
            if start > last_day:
                raise ValueError("reversed_date_range")
            window = (start, last_day + timedelta(days=1))
            date_ranges.append(window)
        elif match["single_date"]:
            day = _parse_date(match["single_date"])
            window = (day, day + timedelta(days=1))
            periods.append(window)
        elif match["iso_year"]:
            window = _iso_window(match["iso_year"], match["iso_period"])
            periods.append(window)
        elif match["english_month"]:
            month = _ENGLISH_MONTHS[match["english_month"].casefold()]
            window = _calendar_window(int(match["english_year"]), "tháng", month)
            periods.append(window)
        elif match["q_number"]:
            number = match["q_number"].casefold()
            quarter = _ROMAN_QUARTERS[number] if number in _ROMAN_QUARTERS else int(number)
            window = _calendar_window(_full_year(match["q_short_year"] or match["q_year"]), "quý", quarter)
            periods.append(window)
        elif match["half"]:
            year, first_half = int(match["half_year"]), "đầu" in match["half"].casefold()
            window = (date(year, 1, 1), date(year, 7, 1)) if first_half else (date(year, 7, 1), date(year + 1, 1, 1))
            periods.append(window)
        elif match["modified_year"]:
            partial.append(("năm", int(match["modified_year_value"])))
            continue
        elif match["whole_year"]:
            window = _calendar_window(int(match["whole_year"]), "năm", 1)
            periods.append(window)
        elif match["month_range"]:
            year = _full_year(match["range_year"] or match["range_year4"])
            first, last = int(match["range_from"]), int(match["range_to"])
            if first > last:
                raise ValueError("reversed_date_range")
            window = (date(year, first, 1), _calendar_window(year, "tháng", last)[1])
            periods.append(window)
        else:
            if match["t_month"]:
                kind, number, year = "tháng", int(match["t_month"]), match["t_year"]
            else:
                kind, number, year = match["kind"].casefold(), int(match["number"]), match["year"]
            if match["short_year"]:
                # Chỉ còn tác dụng cho caller gọi thẳng (plan_revision); analyze_ticket đã nở 20–39 trước đó.
                short = _short_year(match["short_year"])
                if short is None:  # "năm 99": không đoán thế kỷ → thiếu năm, hỏi lại
                    partial.append((kind, number))
                    continue
                year = str(short)
            if not year and kind == "tháng":
                # Trước chỉ áp khi so sánh; câu gộp nhiều tháng ("gộp tháng 8 và tháng 9 năm 2026") cũng cần.
                shared_year = _SHARED_MONTH_YEAR.match(ticket.question, match.end())
                if shared_year:
                    year = shared_year[1] or shared_year[2]
            if year:
                window = _calendar_window(_full_year(year), kind, number)
            elif (
                hint_match is not None
                and hint is not None
                and kind == ("tuần" if hint_match[2].upper().startswith("W") else "tháng")
                and number == int(hint_match[2].upper().removeprefix("W"))
            ):
                window = hint
            else:
                bare.append((kind, number, explicit_period_roles(ticket.question, match)))
                continue
            periods.append(window)
        if comparing:
            for role in explicit_period_roles(ticket.question, match):
                if role in roles and roles[role] != window:
                    raise ValueError("conflicting_comparison_roles")
                roles[role] = window
    for kind, number, named_roles in bare:
        repeated = _repeated_period(kind, number, [*periods, *date_ranges]) if comparing else None
        if repeated is None:
            partial.append((kind, number))
            continue
        for role in named_roles:
            if roles.setdefault(role, repeated) != repeated:
                raise ValueError("conflicting_comparison_roles")
    if not comparing and date_ranges:
        periods = [
            period
            for period in periods
            if not any(period[0] <= start and end <= period[1] for start, end in date_ranges)
        ]
    # "Tháng 10 thế nào?" rồi dòng làm rõ "Tháng 10/2026" (bấm chip hay tự gõ): "tháng 10" trơn đã có năm
    # ở dòng sau, không còn thiếu. Chỉ xét dòng làm rõ, đúng số tháng; năm ngoài coverage vẫn do coverage chặn.
    _, *clarifications = ticket.question.split("\n")
    clarified = {
        int(match["t_month"] or match["number"])
        for line in clarifications
        for match in PERIOD_TOKEN.finditer(line)
        if (match["t_month"] and match["t_year"])
        or (match["kind"] and match["kind"].casefold() == "tháng" and match["year"])
    }
    partial = [(kind, number) for kind, number in partial if not (kind == "tháng" and number in clarified)]
    return list(dict.fromkeys([*periods, *date_ranges])), partial, hint, roles


# "nhầm, tháng 10/2026", "à không, tháng 9/2026", "đổi sang tháng 8/2026". "không tháng 9" (thiếu dấu phẩy) là loại trừ, không nhận.
_CHANGES_MIND = re.compile(
    r"^\s*(?:à\s+)?(?:không|ko)\s*,|(?<!\w)(?:à|ờ|nhầm|nham|lộn|lon|cơ|(?:đổi|doi|chuyển|chuyen)\s+(?:sang|qua|thành|thanh))(?!\w)", re.IGNORECASE,
)
_PART_OF_A_RANGE = re.compile(r"(?<!\w)(?:từ|tu|đến|den|tới|toi|hết|trước|sau|đầu|giữa|cuối|from|to|since)\s*$", re.IGNORECASE)


def _is_another_period(before: str, old: re.Match[str], partial: tuple[str, int], picked: str, rest: str) -> bool:
    """Whether an answer moves the question to another month / week instead of giving the missing year.

    "chi phí tháng 10" → app: "Tháng 10/2026?" → "à thôi tháng 11/2026 đi": it kept asking for month 10. Not for one end of a range or
    a trend, where a second period adds to the first ("xu hướng từ tháng 8" → "tháng 11/2026").
    """
    if not only_filler(_CHANGES_MIND.sub("", rest)) or _PART_OF_A_RANGE.search(before[:old.start()]) or speaks_of_a_series(before):
        return False
    windows, _, date_range, _ = ticket_periods(PlannerTicket(question=picked), comparing=False)
    if len(windows) != 1 or date_range:
        return False
    [(start, end)], (kind, number) = windows, partial
    if kind == "tuần":
        return (end - start).days == 7 and start.isocalendar().week != number
    return kind == "tháng" and 28 <= (end - start).days <= 31 and start.month != number


def replace_uncovered_period(question: str) -> str:
    """Put the period a Manager re-picked in place of the one the data does not hold.

    "ROAS báo cáo tháng 5/2026" → app: "Dữ liệu hiện có từ 08/2026 đến 11/2026 — chọn kỳ…" → "tháng 9/2026".
    Joined as is, the two months read as a comparison and the Manager gets three more questions. The answer
    replaces the old month: "ROAS báo cáo tháng 9/2026". Without a year ("Tháng 10") it is the only month 10 in the
    data, the app has just said which months those are. An answer line that says more than the period stays.

    Only when an answer line names exactly one period, the lines before it name exactly one, that one is not
    fully covered by any domain (or lacks its year and the answer names another one, ``_is_another_period``), and no line
    compares anything. Everything else is returned unchanged.
    """
    lines = question.split("\n")
    index = 0
    while (index := index + 1) < len(lines):
        before, answer = "\n".join(lines[:index]), lines[index]
        old, new = list(PERIOD_TOKEN.finditer(before)), list(PERIOD_TOKEN.finditer(answer))
        if len(old) != 1 or len(new) != 1 or re.search(rf"(?<!\w)(?:{COMPARE_WORDS})(?!\w)", f"{before}\n{answer}", re.IGNORECASE):
            continue
        try:
            windows, partial, _, _ = ticket_periods(PlannerTicket(question=old[0][0]), comparing=False)
        except (ValueError, OverflowError):
            continue
        rest = answer[:new[0].start()] + answer[new[0].end():]
        picked = new[0][0] if re.search(r"\d", rest) else _with_covered_year(new[0][0])  # "tháng 10 và 11": không chỉ là tháng 10
        if len(partial) == 1 and not windows and _is_another_period(before, old[0], partial[0], picked, rest):
            rest = ""
        elif partial or len(windows) != 1 or any(item.covers(*windows[0]) for item in data_coverage().values()):
            continue
        logger.info("planner_uncovered_period_replaced")
        lines[:index] = (before[:old[0].start()] + picked + before[old[0].end():]).split("\n")
        if only_filler(rest):
            del lines[index]
            index -= 1
        else:
            lines[index] = answer[:new[0].start()] + picked + answer[new[0].end():]
    return "\n".join(lines)


def replace_by_answered_range(question: str) -> str:
    """Let an answer that is only a range ("tuần 41/2026 đến tuần 43/2026") replace the one period asked before it.

    "xu hướng … theo tuần trong tháng 10/2026" → app: "Ghi rõ khoảng …, ví dụ tuần 41/2026 đến tuần 43/2026." → the Manager sends
    that example. Joined as is, the month and the range conflict and the app asked again, for ever (2026-12-27).
    """
    lines = question.split("\n")
    for index in range(len(lines) - 1, 0, -1):
        before, answer = "\n".join(lines[:index]), lines[index]
        old, new = list(PERIOD_TOKEN.finditer(before)), list(PERIOD_TOKEN.finditer(answer))
        if len(old) != 1 or len(new) != 2 or not joins_range(answer[new[0].end():new[1].start()]):
            continue
        if not only_filler(answer[:new[0].start()] + answer[new[1].end():]):
            continue
        logger.info("planner_period_replaced_by_range")
        picked = answer[new[0].start():new[1].end()]
        merged = before[:old[0].start()] + picked[0].lower() + picked[1:] + before[old[0].end():]
        return "\n".join([merged, *lines[index + 1:]])
    return question


def _with_covered_year(period: str) -> str:
    """Return "tháng 10/2026" for "Tháng 10" when the data holds that month in exactly one year, else ``period`` as typed."""
    windows, partial, _, _ = ticket_periods(PlannerTicket(question=period), comparing=False)
    if windows or len(partial) != 1 or partial[0][0] != "tháng":
        return period
    years = {month.year for month in _covered_months(data_coverage()) if month.month == partial[0][1]}
    return f"tháng {partial[0][1]}/{years.pop()}" if len(years) == 1 else period


def asks_in_weeks(question: str) -> bool:
    """Return whether the question talks in weeks: "theo tuần", "từng tuần", or every period it names is a week.

    The ticket's own grain is "month" unless somebody picks another one, and the Manager screen has nothing to pick
    it with, so "doanh thu tuần 40/2026" arrives as a month ticket. What the question says wins.
    """
    if WEEKLY.search(_strip_accents(question)):
        return True
    tokens = list(PERIOD_TOKEN.finditer(question))
    return bool(tokens) and all(
        (token["kind"] or "").casefold() == "tuần" or (token["iso_period"] or "").upper().startswith("W") for token in tokens
    )


def joins_range(text: str) -> bool:
    """Return whether the words between two periods make them one range: "đến", "tới hết", "cho đến", "-"."""
    return _RANGE_SEPARATOR.fullmatch(_strip_accents(text)) is not None


def range_ends(question: str, windows: list[Period]) -> tuple[Period, Period] | None:
    """Return the first and last period of "tháng 8/2026 đến tháng 10/2026", None when the question is not one such range."""
    tokens = list(PERIOD_TOKEN.finditer(question))
    if len(tokens) != 2 or len(windows) != 2:
        return None
    return (windows[0], windows[1]) if joins_range(question[tokens[0].end():tokens[1].start()]) else None


def _with_range_year(ticket: PlannerTicket) -> PlannerTicket:
    """Give the first month of "tháng 8 đến tháng 10/2026" the year written after the last one."""
    return ticket.model_copy(update={"question": _TREND_MONTH_RANGE.sub(r"tháng \1/\4 \2 \3", ticket.question)})


def resolve_periods(ticket: PlannerTicket, comparing: bool) -> tuple[Period | None, Period | None]:
    windows, partial, hint, roles = ticket_periods(ticket, comparing)
    if partial and not comparing and not _PARTIAL_MONTH.search(ticket.question):  # "từ giữa tháng 8 đến…" không phải cả tháng 8
        ticket = _with_range_year(ticket)
        windows, partial, hint, roles = ticket_periods(ticket, comparing)
    if not comparing:
        if partial:
            if hint is not None:
                raise ValueError("conflicting_period_hint")
            return None, None
        if not windows:
            return hint, None
        # "đến" giữa 2 kỳ = lấy cả đoạn giữa. Câu hỏi thay đổi ("… tăng bao nhiêu") thì tổng là số sai → vẫn hỏi lại.
        ends = range_ends(ticket.question, windows)
        if ends and ends[0][0] < ends[1][0] and not _speaks_per_period(ticket.question):
            windows = [(ends[0][0], ends[1][1])]
        windows.sort()
        if any(previous[1] != current[0] for previous, current in zip(windows, windows[1:])):
            raise ValueError("non_contiguous_periods")
        target = (windows[0][0], windows[-1][1])
        if hint is not None and hint != target:
            raise ValueError("conflicting_period_hint")
        return target, None

    if len(windows) > 2 or partial:
        raise ValueError("ambiguous_comparison_periods")

    target = roles.get("target")
    base = roles.get("base")
    if target is not None and target == base:
        raise ValueError("conflicting_comparison_roles")
    if len(windows) == 2:
        if target is None and base is None:
            if windows[0][0] == windows[1][0]:
                raise ValueError("ambiguous_comparison_periods")
            base, target = sorted(windows)
        elif target is None:
            target = next(window for window in windows if window != base)
        elif base is None:
            base = next(window for window in windows if window != target)
        if hint is not None and hint != target:
            raise ValueError("conflicting_period_hint")
        return target, base

    if windows and base is None:
        target = windows[0]
    if hint is not None:
        if (target is not None and target != hint) or base == hint:
            raise ValueError("conflicting_period_hint")
        target = hint
    return target, base


def _speaks_per_period(question: str) -> bool:
    """Return whether the question compares periods or wants them one by one ("so với", "tăng", "theo từng tháng")."""
    return bool(_PER_PERIOD_WORDS.search(question) or _PER_PERIOD_WORDS_FOLDED.search(question))


def speaks_of_a_series(question: str) -> bool:
    """Return whether a word says how several periods are read: compared, one by one, or added up."""
    return _speaks_per_period(question) or _cumulative_wording(question) or bool(_SERIES_WORDS.search(_strip_accents(question)))


def _cumulative_wording(question: str) -> bool:
    """Return whether the question uses an aggregation word without a comparison / per-period word."""
    return bool(_CUMULATIVE_WORDS.search(question)) and not _speaks_per_period(question)


def only_names_a_range(question: str, any_metric: bool = False) -> bool:
    """Return whether the question is one money metric + "<period> đến <period>", channels and filler words, nothing else.

    "2 tháng gần đây" answered with "Tháng 10/2026 đến tháng 11/2026" is such a question. So is "chi phí" or "chi bao nhiêu"
    without "quảng cáo": the only spend here is ad spend, and any other word ("nhân sự") fails the check at the end.
    ``any_metric`` also takes ROAS and a metric not settled yet ("doanh thu t9 - t10/2026").

    The LLM reads such a question as a trend one time and as a total the next (eval/weeks W02). Any other word
    ("diễn biến", "theo dõi", "ra sao") may ask for the values one by one → False, the LLM's reading stands.
    "theo từng kênh" is one row per channel over the whole range (eval/channels C07), ROAS included.
    """
    whole = without_split_words(question)
    text = without_relative_span(_metric_text(_TREND_MONTH_RANGE.sub(r"tháng \1/\4 \2 \3", whole)))
    tokens = list(PERIOD_TOKEN.finditer(text))
    if len(tokens) != 2 or not joins_range(text[tokens[0].end():tokens[1].start()]):
        return False
    text = f"{text[:tokens[0].start()]} {text[tokens[1].end():]}"
    metrics, spans = _metric_label_matches(text, _metric_vocabulary(None))
    if not metrics and (spend := _SPEND_WORDS.search(text)):
        metrics, spans = {"ad_spend"}, [spend.span()]
    if any_metric and not metrics and (family := _UNSETTLED_METRIC.search(text)):
        metrics, spans = {"any"}, [family.span()]
    if len(metrics) != 1 or (whole == question and not any_metric and not metrics <= _MONEY_METRICS):
        return False
    for start, end in sorted(spans, reverse=True):
        text = f"{text[:start]} {text[end:]}"
    return set(re.findall(r"\w+", text)) <= _RANGE_FILLER


def _non_contiguous_periods(ticket: PlannerTicket) -> bool:
    """Return whether the periods named in the question have a gap ("tháng 8 và tháng 10/2026")."""
    try:
        resolve_periods(ticket, False)
    except ValueError as exc:
        return str(exc) == "non_contiguous_periods"
    except OverflowError:
        return False
    return False


def range_intent(ticket: PlannerTicket) -> PlannerIntent | None:
    """Return what a question over several whole months or weeks wants, None when its words do not settle it.

    QUERY_METRIC, one summed value: "Gộp số liệu tháng 8 và tháng 9 năm 2026… tổng", "Q3/2026… tổng cộng", "tổng T8 + T9/2026":
    an aggregation word, no comparison / per-period word ("so với", "biến động", "theo từng tháng"…).
    TREND_ANALYSIS, every period and their sum: a money metric + a range and nothing else ("chi phí từ t8 đến t11/2026", Khuê
    2026-12-27). One row per channel is still one sum.
    """
    adds_up = _cumulative_wording(ticket.question)
    if not adds_up and not only_names_a_range(ticket.question):
        return None
    try:
        target, _ = resolve_periods(ticket, False)
    except (ValueError, OverflowError):
        return None
    if target is None:
        return None
    grain = "week" if asks_in_weeks(ticket.question) else "month"
    count = len(trend_windows(*target, grain, minimum=SHORTEST_SERIES, maximum=2000))
    if count == 0:
        return None
    return PlannerIntent.QUERY_METRIC if adds_up or splits_by_channel(ticket.question) else PlannerIntent.TREND_ANALYSIS


def resolve_trend_range(ticket: PlannerTicket) -> Period | None:
    normalized = _with_range_year(ticket)
    question = normalized.question
    windows, partial, hint, _ = ticket_periods(normalized, False)
    if partial:
        return None
    if ends := range_ends(question, windows):
        first, last = ends
        if first[0] >= last[0] or (hint is not None and hint != last):
            raise ValueError("ambiguous_trend_range")
        return first[0], last[1]
    return resolve_periods(normalized, False)[0]


def latest_periods(target: Period, grain: Literal["month", "week"], limit: int) -> tuple[list[Period], AskedRange] | None:
    """Keep the ``limit`` latest whole periods of a range that holds more than that, None when it holds ``limit`` or fewer.

    Example: "theo tuần từ tháng 8 đến tháng 11/2026" holds 17 whole weeks (W32 to W48) → W37 to W48, and the range as asked.
    """
    start, end = target
    if grain == "week":
        start += timedelta(days=-start.weekday() % 7)
        end -= timedelta(days=end.weekday())
    elif start.day != 1 or end.day != 1:
        return None  # tháng lẻ đầu / cuối: hỏi lại như cũ
    whole = trend_windows(start, end, grain, minimum=1, maximum=2000) if start < end else []
    if len(whole) <= limit:
        return None
    return whole[-limit:], AskedRange(start=target[0], end=target[1], grain=grain, periods=len(whole), kept=limit)


def trend_range_hint(target: Period, grain: Literal["month", "week"]) -> str:
    """Say what a trend needs, with a range the Manager can copy when ``target`` holds 3 whole weeks or more.

    Example: "theo tuần trong tháng 10/2026" → "… 3 đến 12 tuần đầy đủ, liên tiếp, ví dụ tuần 41/2026 đến tuần 43/2026."
    """
    if grain == "month":
        return "Ghi rõ khoảng từ 3 đến 12 tháng đầy đủ, liên tiếp."
    first = target[0] + timedelta(days=-target[0].weekday() % 7)  # thứ Hai đầu tiên trong khoảng
    weeks = (target[1] - first).days // 7
    text = "Ghi rõ khoảng từ 3 đến 12 tuần đầy đủ, liên tiếp"
    if weeks < 3:
        return f"{text}."
    last = first + timedelta(weeks=weeks - 1)
    first = max(first, last - timedelta(weeks=11))  # dài quá thì lấy 12 tuần gần nhất
    (year, week, _), (last_year, last_week, _) = first.isocalendar(), last.isocalendar()
    return f"{text}, ví dụ tuần {week}/{year} đến tuần {last_week}/{last_year}."


def explicit_low_ratio(question: str) -> float | None:
    ratios = set()
    for number, percent in RATIO_TOKEN.findall(question):
        value = Decimal(number.replace(",", "."))
        if percent:
            value /= 100
        ratios.add(value)
    if not ratios:
        return None
    if len(ratios) != 1:
        raise ValueError("conflicting_low_ratio")
    ratio = ratios.pop()
    if not 0 < ratio <= 1:
        raise ValueError("invalid_low_ratio")
    return float(ratio)


def _inside_one_period(start: date, end: date, grain: Literal["month", "week"]) -> bool:
    last = end - timedelta(days=1)
    if grain == "week":
        return start.isocalendar()[:2] == last.isocalendar()[:2]
    return (start.year, start.month) == (last.year, last.month)


def _partial_grain_period(
    ticket: PlannerTicket,
    grain: Literal["month", "week"],
    target: tuple[date, date] | None,
    base: tuple[date, date] | None,
) -> bool:
    """Return whether the main or comparison period covers only part of one ``grain`` period.

    True for a day range or single day inside one month / ISO week ("từ 01/10 đến 15/10",
    "ngày 15/10"), which the report would label as the whole period; with grain week, for
    any period that does not start and end on a Monday (e.g. a whole month labelled by
    week); and, with any grain, for wording such as "nửa đầu tháng 10" or "7 ngày đầu
    tháng 10" that the resolver widens to the whole month. With grain month, also for a
    range over several months whose first or last month is partial ("từ 15/08 đến
    31/10"). A month-aligned range spanning several months ("tháng 8 và tháng 9",
    "quý 3") is left to plan_builder: summed for query_metric, refused otherwise.
    """
    periods = [period for period in (target, base) if period is not None]
    if any(_inside_one_period(*period, grain) and not is_full_grain_period(*period, grain) for period in periods):
        return True
    # Grain tuần: kỳ phải tròn tuần (đầu và cuối đều là thứ Hai), nếu không báo cáo gắn nhãn tuần sai ngày.
    if grain == "week" and any(start.weekday() != 0 or end.weekday() != 0 for start, end in periods):
        return True
    # Grain tháng: khoảng nhiều tháng cũng phải tròn tháng ở cả 2 đầu, nếu không plan_builder
    # sẽ cộng dồn / gắn nhãn "08–10/2026" cho số liệu chỉ từ 15/08.
    if grain == "month" and any(start.day != 1 or end.day != 1 for start, end in periods):
        return True
    # Cụm "N ngày đầu / nửa đầu tháng": LLM có thể trả grain tuần lẫn tháng → kiểm với mọi grain.
    return bool(periods) and bool(_PARTIAL_MONTH.search(ticket.question))


def period_coverage_issue(
    domains: Iterable[str], periods: Iterable[tuple[date, date] | None],
) -> PlannerAnalysis | None:
    """Ask back when any month of a resolved period lies outside the domains' data coverage.

    Coverage of several domains is their overlap. A period only partly inside ("Q3/2026"
    with data from 08/2026) is outside too, because the missing month would read as 0.
    The warning log carries only the periods and domains, never the question.

    Args:
        domains: Domains of the analysis, e.g. ``["marketing", "sales"]``.
        periods: Resolved ``(start, end)`` windows, end exclusive; None entries are skipped.

    Returns:
        A needs_clarification analysis without proposal, e.g. suggestion
        "Dữ liệu hiện có từ 08/2026 đến 11/2026 …", or None when every period is covered.
    """
    coverage = [data_coverage()[Domain(name)] for name in domains]
    windows = [window for window in periods if window is not None]
    if not coverage or not windows:
        return None
    first = max(item.first_month for item in coverage)
    last = min(item.last_month for item in coverage)
    if all(item.covers(*window) for item in coverage for window in windows):
        return None
    logger.warning(
        "period_outside_coverage periods=%s domains=%s",
        ",".join(f"{start.isoformat()}..{end.isoformat()}" for start, end in windows),
        ",".join(sorted(str(name) for name in domains)),
    )
    return PlannerAnalysis(
        status=PlannerStatus.NEEDS_CLARIFICATION,
        suggestions=[f"Dữ liệu hiện có từ {first:%m/%Y} đến {last:%m/%Y} — chọn kỳ nằm trong khoảng này."],
    )


# Từ được phép còn lại trong câu "metric + kỳ + phạm vi kênh" (AR12 N90): từ hỏi + từ phạm vi kênh + kênh catalog.
_COVERAGE_ONLY_WORDS = _METRIC_REQUEST_WORDS | frozenset(
    "không tính gồm chỉ lấy riêng trừ tru ngoại loại ngoài bỏ ra và với kênh của các nhé nha ạ số liệu".split()
) | frozenset(CHANNEL_DISPLAY)


def _unsupported_period_coverage_issue(
    ticket: PlannerTicket, vocabulary: _MetricVocabulary,
) -> PlannerAnalysis | None:
    """Turn an LLM ``unsupported`` back into a period ask-back when the only problem is coverage (AR12 N90).

    Live: "chi phí quảng cáo quý 3/2026, không tính email và tru Facebook" came back
    ``unsupported`` although Q3/2026 only lies partly outside the data (08–11/2026), which the
    contract answers with an ask-back. Only a question made of nothing but catalog metric
    labels, explicit periods and channel scope words qualifies; any other word (forecast,
    write, SQL, a threshold, "top", an unknown subject) keeps the LLM refusal. Sales-only
    metrics with a channel filter stay refused too.

    Returns:
        The ``period_coverage_issue`` ask-back, or None to keep ``unsupported``.
    """
    question = _metric_text(ticket.question)
    if _outside_single_metric(question):
        return None
    metrics, covered = _metric_label_matches(question, vocabulary)
    if not metrics or sales_channel_filter_issue(question, metrics):
        return None
    rest = "".join(" " if any(start <= i < end for start, end in covered) else char for i, char in enumerate(question))
    words = PERIOD_TOKEN.sub(" ", rest).replace(",", " ").replace(".", " ").split()
    if not set(word.strip("!?;:") for word in words) <= _COVERAGE_ONLY_WORDS:
        return None
    try:
        windows, _, _, _ = ticket_periods(ticket, comparing=False)
    except (ValueError, OverflowError):
        return None
    domains = {str(domain) for metric in metrics for domain in METRIC_REGISTRY[metric].domains}
    return period_coverage_issue(domains, windows)


_MAX_PERIOD_CHIPS = 3


def _covered_months(domains: Iterable[str]) -> list[date]:
    """List the first day of every month covered by all ``domains``, newest first."""
    coverage = [data_coverage()[Domain(name)] for name in domains]
    if not coverage:
        return []
    first = max(item.first_month for item in coverage)
    month = min(item.last_month for item in coverage)
    months = []
    while month >= first:
        months.append(month)
        month = (month - timedelta(days=1)).replace(day=1)
    return months


def relative_chips(question: str, months: list[date]) -> list[str]:
    """Buttons for "tuần trước", "3 tháng gần nhất"… inside ``months`` (covered months, newest first); ``[]`` when none is named."""
    if not months:
        return []
    end = (months[0].replace(day=28) + timedelta(days=4)).replace(day=1)
    return relative_period_buttons(question, as_of_date(), lambda first, last: months[-1] <= first and last <= end)


def _period_chips(ticket: PlannerTicket, domains: Iterable[str]) -> list[str]:
    """Build month chips from the domains' data coverage, e.g. ``["Tháng 11/2026", "Tháng 10/2026"]``.

    A month the question names without a year ("Tháng 10 thế nào?") gives only that month in
    each covered year; a relative period ("tuần trước", "3 tháng gần nhất") gives that period first, in
    its own unit; otherwise the ``_MAX_PERIOD_CHIPS`` newest covered months. Newest first.
    """
    months = _covered_months(domains)
    if chips := relative_chips(ticket.question, months):
        return chips
    try:
        _, partial, _, _ = ticket_periods(ticket, comparing=False)
    except (ValueError, OverflowError):
        partial = []
    asked = {number for kind, number in partial if kind == "tháng"}
    chosen = [month for month in months if month.month in asked] or months
    return [f"Tháng {month.month}/{month.year}" for month in chosen[:_MAX_PERIOD_CHIPS]]
