"""Planner: planner patterns (split from planner.py, which re-exports it)."""

import re
from collections.abc import Iterable
from datetime import date
from typing import Literal
from unicodedata import combining, normalize

from src.agents.query_registry import (
    CHANNEL_ALIASES,
    EXCLUSION_CHANNELS,
)

Grain = Literal["week", "month"]
Period = tuple[date, date]
_ENGLISH_MONTHS = {
    name: number
    for number, name in enumerate(
        "january february march april may june july august september october november december".split(), start=1,
    )
}
_DATE_TOKEN = r"(?:\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})"
PERIOD_TOKEN = re.compile(
    # "01/08/2026 đến 31/10/2026", "từ 01/08/2026 đến hết ngày 31/10/2026" (H17): ngày cuối tính trọn.
    rf"(?P<date_range>\b{_DATE_TOKEN}\s*(?:(?:đến|tới)(?:\s+hết(?:\s+ngày)?)?|to|[-–—])\s*{_DATE_TOKEN}\b)"
    rf"|(?P<single_date>\b{_DATE_TOKEN}\b)"
    r"|\b(?P<iso_year>[0-9]{4})-(?P<iso_period>W[0-9]{2}|0[1-9]|1[0-2])\b"
    rf"|\b(?P<english_month>{'|'.join(_ENGLISH_MONTHS)})\s+(?P<english_year>[0-9]{{4}})\b(?!-\d)"
    # Quý: "Q3/2026", "Q3/26", "Q3 năm 2026", "Q3 2026", "quý 3 năm 2026", "quý III/2026" → 3 tháng của quý.
    # Đứng trước whole_year để "Q3 năm 2026" không bị đọc thành cả năm 2026.
    r"|\b(?:q|quý\s+)(?P<q_number>[1-4]|iv|i{1,3})"
    r"(?:\s*/\s*(?P<q_short_year>[0-9]{4}|[0-9]{2})|(?:\s+năm)?\s+(?P<q_year>[0-9]{4}))\b"
    # Tháng viết tắt: "T8", "T9/2026", "T9/26", "T11 năm 2026" (HO1, cả "t11 năm nay" sau resolve_this_year).
    r"|\bt(?P<t_month>1[0-2]|0?[1-9])(?:(?:\s*/\s*|\s+năm\s+)(?P<t_year>[0-9]{4}|[0-9]{2}))?\b(?![/-]\d)"
    # Nửa năm: "nửa đầu / 6 tháng đầu năm 2026" = T1–T6, "nửa cuối / 6 tháng cuối" = T7–T12.
    r"|\b(?P<half>nửa\s+(?:đầu|cuối)|(?:6|sáu)\s+tháng\s+(?:đầu|cuối))\s+năm\s+(?P<half_year>[0-9]{4})\b"
    # Từ bổ nghĩa chưa hiểu trước "năm YYYY" ("đầu năm", "3 tháng năm"…): gom vào token để KHÔNG
    # bị đọc thành cả năm; token này là kỳ chưa đầy đủ (partial) như "tháng 10" thiếu năm.
    r"|\b(?P<modified_year>(?:đầu|cuối|giữa|nửa|mấy\s+tháng|vài\s+tháng|[0-9]{1,2}\s+tháng)"
    r"\s+(?:đầu\s+|cuối\s+)?năm\s+(?P<modified_year_value>[0-9]{4}))\b"
    # "năm 2026" / "cả năm 2026" không có từ bổ nghĩa = cả năm.
    r"|\b(?:cả\s+)?năm\s+(?P<whole_year>[0-9]{4})\b"
    # Khoảng tháng dùng chung năm ở tháng cuối: "từ tháng 8 đến hết tháng 11 năm 2026" (H01),
    # "từ tháng 9 tới hết tháng 11/2026" (J16), "kể từ tháng 8 cho tới hết tháng 11/2026" (K19) → [1/8, 1/12).
    # Năm 2 chữ số ("tháng 11/26", "tháng 11 năm 26") chỉ sau "/" hoặc "năm", như "T9/26"; cách trống thì phải đủ 4 số.
    # Viết tắt "từ t8 đến t10 năm 2026" (HO1 K45) cũng là khoảng tháng.
    r"|\b(?P<month_range>(?:kể\s+)?từ\s+(?:tháng\s+|t)(?P<range_from>1[0-2]|0?[1-9])"
    r"\s+(?:đến|tới|cho\s+tới|cho\s+đến)\s+(?:hết\s+)?(?:tháng\s+|t)(?P<range_to>1[0-2]|0?[1-9])"
    r"(?:(?:\s*/\s*|\s+năm\s+)(?P<range_year>[0-9]{4}|[0-9]{2})|\s+(?P<range_year4>[0-9]{4})))\b"
    r"|\b(?P<kind>tháng|tuần|quý)\s+(?P<number>[0-9]{1,2})\b"
    r"(?:\s*(?:/|năm\s+|\s+)\s*(?P<year>[0-9]{4})\b"
    # Năm 2 chữ số chỉ nhận sau chữ "năm" ("tháng 11 năm 26"); khoảng hợp lệ kiểm ở ticket_periods.
    r"|\s+năm\s+(?P<short_year>[0-9]{2})\b(?!/\d))?",
    re.IGNORECASE,
)
# Mốc thời gian trôi theo ngày hỏi ("tháng này", "tuần rồi"): cùng chữ nhưng hôm khác là câu khác → không dùng lại (ticket_reuse, question_frames).
# Chạy trên bản bỏ dấu; bắt dư thì chỉ mất nhanh (đi đường thường), bắt sót mới sai.
MOVING_TIME = re.compile(
    r"\b(?:nay|truoc|roi|vua|gan nhat|gan day|moi nhat|moi day|hien tai|(?:hom|tuan|thang|quy|nam) qua|(?:den|toi|bay) gio|tu dau|"
    r"trc|r|hnay|hqua|bgio|bh|"  # gõ tắt: "tháng trc", "tuần r"
    r"last|this|current|recent|latest|now|today|yesterday|[ymq]td)\b"
)
# "từng tuần", "theo tuần", "hàng tuần": chạy trên bản bỏ dấu.
WEEKLY = re.compile(r"(?<!\w)(?:tung|moi|theo|cac|hang)\s+tuan(?!\w)|(?<!\w)weekly(?!\w)", re.IGNORECASE)
_SHORT_YEAR_AFTER_NAM = re.compile(r"(?<!\w)(năm\s+)([0-9]{2})(?!\w|/\d)", re.IGNORECASE)


def _short_year(digits: str) -> int | None:
    """Return 2000 + NN for "năm NN" with NN in 20–39, else None (no century guess → ask back)."""
    short = int(digits)
    return 2000 + short if 20 <= short <= 39 else None


# "năm nay" / "nam nay"; "tháng 11 này", "t11 này" (có số tháng). "tháng này" trơn là kỳ tương đối → không đụng.
_THIS_YEAR = re.compile(r"\b(?:năm|nam)\s+nay\b", re.IGNORECASE)
_MONTH_THIS = re.compile(r"\b((?:tháng|thang)\s*(?:1[0-2]|0?[1-9])|t(?:1[0-2]|0?[1-9]))\s+(?:này|nay)\b(?!\s*/)", re.IGNORECASE)


def resolve_this_year(question: str, year: int) -> str:
    """Rewrite "năm nay" as "năm <year>" and "tháng N này" as "tháng N năm <year>".

    ``year`` is the data snapshot year (``as_of_date``), so "t11 năm nay" → "t11 năm 2026".
    Example: "tháng 11 này được bao nhiêu" → "tháng 11 năm 2026 được bao nhiêu"; "tháng này" is kept.
    """
    question = _THIS_YEAR.sub(f"năm {year}", question)
    return _MONTH_THIS.sub(lambda m: f"{m[1]} năm {year}", question)


def _expand_short_years(question: str) -> str:
    """Rewrite "năm NN" as "năm 20NN" when ``_short_year`` accepts NN.

    Applied once to the working copy in ``analyze_ticket``; the caller's ticket is unchanged.
    Example: "Tháng 11 năm 26" → "Tháng 11 năm 2026"; "năm 99", "năm 2026", "26/27" are kept.
    """

    def expand(match: re.Match[str]) -> str:
        year = _short_year(match[2])
        return match[0] if year is None else f"{match[1]}{year}"

    expanded = _SHORT_YEAR_AFTER_NAM.sub(expand, question)
    return _spell_out_periods(expanded)


_YEAR_TAIL = r"(?:\s*/\s*|\s+năm\s+)([0-9]{4})"
# "tháng 9 và 10 năm 2026", "tháng 8, 9, 10 và 11 năm 2026", "tháng 9 và tháng 10/2026": 1 năm chung ở cuối.
_MONTH_LIST = re.compile(
    rf"\btháng\s+(1[0-2]|0?[1-9])((?:\s*(?:,|và|\+)\s*(?:tháng\s+)?(?:1[0-2]|0?[1-9])\b)+){_YEAR_TAIL}\b", re.IGNORECASE
)
# "T11.2026", "tháng 11.2026"
_DOTTED_MONTH = re.compile(r"\b(?:tháng\s*|t)(1[0-2]|0?[1-9])\.([0-9]{4})\b", re.IGNORECASE)
# "(từ) đầu quý IV/2026 đến hết tháng 11": tháng cuối không ghi năm → lấy năm của quý.
_QUARTER_TO_MONTH = re.compile(
    rf"\b(?:từ\s+)?(?:đầu\s+)?quý\s+(iv|i{{1,3}}|[1-4]){_YEAR_TAIL}\s+(?:đến|tới)\s+(?:hết\s+)?tháng\s+(1[0-2]|0?[1-9])\b(?!\s*(?:/|năm))",
    re.IGNORECASE,
)
# "tháng 8 tới hết tháng 10/2026" (thiếu "từ") → dạng month_range "từ tháng 8 đến hết tháng 10/2026".
# Không viết lại khi "tháng" có từ bổ nghĩa đứng trước ("giữa tháng 8 tới …"): chèn "từ" sẽ tách "giữa" khỏi
# "tháng" → _PARTIAL_MONTH không còn bắt → ra kỳ từ ngày 1 (số sai, không hỏi lại).
_BARE_MONTH_RANGE = re.compile(
    rf"(?<!từ )(?<!giữa )(?<!đầu )(?<!cuối )(?<!nửa )\btháng\s+(1[0-2]|0?[1-9])\s+(?:đến|tới)\s+(?:hết\s+)?tháng\s+(1[0-2]|0?[1-9]){_YEAR_TAIL}\b", re.IGNORECASE
)
_QUARTER_FIRST_MONTH = {"i": 1, "ii": 4, "iii": 7, "iv": 10, "1": 1, "2": 4, "3": 7, "4": 10}
_MONTH_WORDS = {
    "một": 1, "giêng": 1, "hai": 2, "ba": 3, "tư": 4, "bốn": 4, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9,
    "mười": 10, "mười một": 11, "mười hai": 12, "chạp": 12,
}
# "tháng mười một năm 2026" → "tháng 11 năm 2026". "mười một"/"mười hai" đứng trước "mười" trong alternation.
_MONTH_WORD = re.compile(
    r"\btháng\s+(mười\s+một|mười\s+hai|giêng|chạp|một|hai|ba|tư|bốn|sáu|bảy|tám|chín|mười)\b", re.IGNORECASE
)
# "tháng năm" chỉ là tháng 5 khi ngay sau là "năm <số năm>"; "tháng năm 2026" (= tháng, năm 2026) giữ nguyên.
_MONTH_NAM = re.compile(r"\btháng\s+năm(?=\s+năm\s+[0-9]{4}\b)", re.IGNORECASE)


def _spell_out_periods(question: str) -> str:
    """Rewrite period wordings the period parser misses into forms it reads.

    Example: "tháng 9 và 10 năm 2026" → "tháng 9/2026 và tháng 10/2026"; "T11.2026" → "tháng 11/2026";
    "đầu quý IV/2026 đến hết tháng 11" → "từ tháng 10 đến hết tháng 11/2026";
    "tháng 8 tới hết tháng 10/2026" → "từ tháng 8 đến hết tháng 10/2026".
    Month words are turned into numbers first: "tháng mười một năm 2026" → "tháng 11 năm 2026";
    "tháng năm" becomes 5 only before "năm <year>".
    """

    def month_list(match: re.Match[str]) -> str:
        months = [match[1], *re.findall(r"(1[0-2]|0?[1-9])\b", match[2])]
        spelled = [f"tháng {int(month)}/{match[3]}" for month in months]
        return ", ".join(spelled[:-1]) + " và " + spelled[-1]

    def quarter_to_month(match: re.Match[str]) -> str:
        first, last = _QUARTER_FIRST_MONTH[match[1].casefold()], int(match[3])
        return match[0] if last < first else f"từ tháng {first} đến hết tháng {last}/{match[2]}"

    question = _MONTH_NAM.sub("tháng 5", question)
    question = _MONTH_WORD.sub(lambda m: f"tháng {_MONTH_WORDS[' '.join(m[1].casefold().split())]}", question)
    question = _DOTTED_MONTH.sub(lambda m: f"tháng {int(m[1])}/{m[2]}", question)
    question = _QUARTER_TO_MONTH.sub(quarter_to_month, question)
    question = _BARE_MONTH_RANGE.sub(lambda m: f"từ tháng {int(m[1])} đến hết tháng {int(m[2])}/{m[3]}", question)
    return _MONTH_LIST.sub(month_list, question)
_EXCLUSION_PREFIX = r"ngoại\s+trừ|không\s+(?:tính|lấy)|bỏ(?:\s+qua)?|loại(?:\s+trừ)?|trừ|excluding|except"
# "của kênh / ở kênh / kênh / bên Google" (#98): tên kênh đứng sau các từ này cũng là phạm vi lấy kênh.
# Cụm dài trước cụm ngắn; "kênh" không kèm tên kênh catalog phía sau thì bị bỏ qua như "cho" (không phải mệnh đề kênh).
# "kênh" / "bên" ngay sau ", " hoặc "và " là phần tiếp của danh sách trước ("loại trừ Facebook, kênh MySpace"):
# không mở mệnh đề mới, để luật cũ (kênh lạ có nhãn "kênh" trong danh sách → mơ hồ) vẫn áp dụng.
_INCLUSION_PREFIX = (
    r"chỉ(?:\s+lấy|\s+tính|\s+dùng)?|riêng|trên|theo\s+kênh|của\s+kênh|ở\s+kênh"
    r"|(?<!,\s)(?<!và\s)(?:kênh|bên)|cho|only"
)
_CHANNEL_SCOPE = re.compile(
    rf"\b(?:(?P<exclude>{_EXCLUSION_PREFIX})|(?P<include>{_INCLUSION_PREFIX}))"
    r"\s+(?P<label>(?:các\s+)?(?:kênh|channels?)\s+)?",
    re.IGNORECASE,
)


def _keep_tail_regex(tails: Iterable[str]) -> re.Pattern[str]:
    """Build a regex matching one keep tail, optionally after "," and "thì", right after a channel."""
    options = "|".join(r"\s+".join(map(re.escape, tail.split())) for tail in tails)
    return re.compile(rf"\s*,?\s*(?:th[iì]\s+)?(?:{options})(?!\w)", re.IGNORECASE)
# "tt" đứng riêng có thể là TikTok, thực thu hoặc tương tác ("dt đs T10/26 của tt"): không đoán, hỏi lại.
_AMBIGUOUS_TT = re.compile(r"(?<!\w)tt(?!\w)", re.IGNORECASE)
_AMBIGUOUS_TT_SUGGESTION = (
    '"tt" có thể là TikTok, thực thu hoặc tương tác. Nếu là kênh, vui lòng ghi rõ "TikTok".'
)
_ROAS_GAP_LABEL = re.compile(r"(?:(?:phân\s+tích|đối\s+soát|kiểm\s+tra)\s+)?roas\s+gap", re.IGNORECASE)
_QUERY_METRIC_COMPATIBILITY_LABELS = {
    "ad_spend": (
        r"ad[_ ]spend|chi phí quảng cáo|chi tiêu quảng cáo"
        # "campaign nào chi nhiều nhất", "tiêu nhiều tiền quảng cáo nhất"; "chi ít nhất 5 triệu" là ngưỡng.
        r"|(?:chi|tiêu|chi tiêu)(?: tiền)? (?:nhiều|ít)(?: tiền)?(?: quảng cáo)? nhất(?! \d)"
    ),
    "attributed_revenue": r"attributed[_ ]revenue|doanh thu quy gán|doanh thu do nền tảng (?:báo cáo|quy gán)",
    "reconciled_revenue": r"reconciled[_ ]revenue|doanh thu đối soát|doanh thu sau đối soát|doanh thu thuần",
    "reported_roas": r"reported[_ ]roas|roas báo cáo|roas nền tảng",
    # "ROAS thực tế (sau đối soát)" (#130 I1): cụm dài đứng trước để span phủ cả "sau đối soát".
    "reconciled_roas": r"reconciled[_ ]roas|roas đối soát|roas sau đối soát|roas thực tế sau đối soát|roas thực tế"
    # "roas thật" = đối soát; "roas thật sự / thật cao …" chỉ là nhấn mạnh.
    r"|roas thật(?! (?:sự|ra|là|cao|thấp|tốt|tệ))",
}
_METRIC_REQUEST_WORDS = frozenset(
    "cho tôi mình biết xin hỏi xem giúp vui lòng tổng số là bao nhiêu trong vào kỳ có "
    "the what is was total please show me for in of much how".split()
)
# Public families already named in the system prompt. They prevent guesses when
# the approved glossary is unavailable or outside the caller's Knowledge scope.
_PUBLIC_AMBIGUOUS_METRIC_TERMS = frozenset({"doanh thu", "revenue", "roas"})


_METRIC_CLARIFICATION = "Xác nhận một chỉ số thực tế cần lấy trong kỳ."


def _first(metrics: list[str]) -> str | None:
    return metrics[0] if metrics else None


def channel_names_pattern(names: set[str]) -> str:
    return r"(?:" + "|".join(re.escape(name) for name in sorted(names, key=lambda name: (-len(name), name))) + r")(?!\w)"


_CHANNEL_MENTION = re.compile(
    rf"(?<!\w){channel_names_pattern(set(EXCLUSION_CHANNELS) | set(CHANNEL_ALIASES))}", re.IGNORECASE
)


def _strip_accents(text: str) -> str:
    """Remove Vietnamese diacritics, keeping one character per NFC character ("Bỏ đi" → "Bo di")."""
    decomposed = normalize("NFD", normalize("NFC", text))
    stripped = "".join(char for char in decomposed if not combining(char))
    return stripped.replace("đ", "d").replace("Đ", "D")


def folded_regex(pattern: re.Pattern[str]) -> re.Pattern[str]:
    """Return the same regex for accent-stripped text, so a word list is written once ("so\\s+sánh" → "so\\s+sanh")."""
    return re.compile(_strip_accents(pattern.pattern), pattern.flags)


# Từ so sánh dùng chung (1 nguồn): so sánh kênh (planner_channels) và chặn đọc "tổng" thành cộng dồn
# (planner_periods). Trước đây mỗi nơi một bản: "vs" chỉ có bên kênh → "tổng chi phí T10 vs T11" bị cộng dồn.
COMPARE_WORDS = r"so\s+với|so\s+sánh|đối\s+chiếu|chênh\s+lệch|vs|versus"
