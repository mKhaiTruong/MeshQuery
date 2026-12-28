"""An answer that changes its mind about the metric or the channel takes the place of the old one in the question.

"roas tháng 10/2026" → app: "ROAS báo cáo hay đối soát?" → "thôi cho xem chi phí quảng cáo". Joined as typed, the question holds both
metrics and the app asked about the ROAS again: 0 of 12 talks got through (poc/2026-12-28-changed-subject). The same for a channel:
"chi phí quảng cáo facebook tháng 10" → "đổi sang tiktok". Periods have their own rule, ``planner_periods._is_another_period``.

Strict on purpose, no LLM call: the line has to open with words that take something back ("thôi", "nhầm,", "đổi sang"), every other
word in it has to be understood, and the question has to hold exactly one metric / channel to replace. "và tiktok", "không phải tiktok",
"chi phí thì tôi biết rồi" stay as typed.
"""

import logging
import re

from src.agents.planner_channels import canonical_channel
from src.agents.planner_patterns import _CHANNEL_MENTION, COMPARE_WORDS, PERIOD_TOKEN, _strip_accents, folded_regex
from src.agents.planner_periods import speaks_of_a_series

logger = logging.getLogger("ai20k.planner")

# Các mẫu dưới đây chạy trên chữ thường đã bỏ dấu, mỗi ký tự vẫn ở đúng chỗ cũ.
# "không" chỉ là đổi ý khi có dấu phẩy: "không, tiktok" ≠ "không tiktok". "đừng" bỏ dấu không trùng chữ nào ở đây.
_TAKES_BACK = re.compile(
    r"\s*(?:(?:a|o|u|um|uhm|ui|oi)[\s,]+)?(?:(?:khong|ko|k)\s*,|(?:thoi|nham|lon)(?:\s+(?:roi|thoi|nhe))?(?!\w)|(?=(?:doi|chuyen)\s+(?:sang|qua|thanh)(?!\w)))[\s,.]*"
    r"(?:(?:doi|chuyen)\s+(?:sang|qua|thanh)(?!\w)\s*)?",
)
_FILLER = re.compile(r"(?<!\w)(?:cho|minh|toi|em|anh|xem|lay|kenh|di|nhe|nha|a|co|thoi)(?!\w)|[\s,.!]+")
_AD, _REVENUE = r"(?:\s+(?:quang\s+cao|qc))?", r"(?:doanh\s+thu|d\.?t(?:hu)?)"
_RECONCILED = r"(?:doi\s+soat|ds|thuc\s+te|that)"
_SUBJECTS = {  # tên viết đủ → cách gõ. Tên dài đứng trước: "doanh thu quy gán" không được đọc thành "doanh thu".
    "doanh thu quy gán quảng cáo": rf"{_REVENUE}\s+(?:quy\s+gan|qg){_AD}",
    "doanh thu đối soát": rf"{_REVENUE}\s+{_RECONCILED}",
    "ROAS báo cáo": r"roas\s+(?:bao\s+cao|bc)",
    "ROAS đối soát": rf"roas\s+{_RECONCILED}",
    "chi phí quảng cáo": rf"(?:chi\s+phi|cp){_AD}",
    "doanh thu": _REVENUE,
    "ROAS": r"roas",
}
_METRIC = re.compile("|".join(rf"(?<!\w)(?P<m{number}>{words})(?!\w)" for number, words in enumerate(_SUBJECTS.values())))
_NAMES = list(_SUBJECTS)
_COMPARES = folded_regex(re.compile(rf"(?<!\w)(?:{COMPARE_WORDS})(?!\w)", re.IGNORECASE))
_NOT_ONE_CHANNEL = re.compile(r"(?<!\w)(?:tru|ngoai|loai|bo|khong|ko|dung|tung|moi|cac\s+kenh)(?!\w)")


def _fold(text: str) -> str:
    return _strip_accents(text).lower()


def _metric_name(match: re.Match[str]) -> str:
    return _NAMES[int(match.lastgroup[1:])]


def replace_changed_subject(question: str) -> str:
    """Return the question with every "no, the other one" answer worked in; anything not understood in full stays as typed.

    Args:
        question: The first line as asked, then one line per answer.
    """
    lines, index = question.split("\n"), 0
    while (index := index + 1) < len(lines):
        merged = _merge(lines[:index], lines[index])
        if merged is not None:
            logger.info("planner_subject_replaced")
            lines[: index + 1] = merged
            index = len(merged) - 1
    return "\n".join(lines)


def _merge(before: list[str], answer: str) -> list[str] | None:
    folded = _fold(answer)
    opening = _TAKES_BACK.match(folded)
    if opening is None or not opening[0].strip() or len(folded) != len(answer) or "?" in answer or _COMPARES.search(folded):
        return None
    said = folded[opening.end():]
    metrics, channels = list(_METRIC.finditer(said)), list(_CHANNEL_MENTION.finditer(said))
    periods = list(PERIOD_TOKEN.finditer(answer, opening.end()))
    if len(metrics) > 1 or len(channels) > 1 or len(periods) > 1 or not (metrics or channels):
        return None
    left = list(said)
    for start, end in [match.span() for match in (*metrics, *channels)] + [(period.start() - opening.end(), period.end() - opening.end()) for period in periods]:
        left[start:end] = " " * (end - start)
    if _FILLER.sub("", "".join(left)):
        return None

    # Câu trả lời trước đó chỉ chọn loại của chỉ số cũ ("Dùng ROAS báo cáo.") thì đi theo chỉ số cũ.
    kept = [line for line in before[1:] if not (metrics and re.fullmatch(rf"\s*(?:dung\s+)?(?:{_METRIC.pattern})\s*\.?\s*", _fold(line)))]
    text = "\n".join([before[0], *kept])
    if len(_fold(text)) != len(text) or _COMPARES.search(_fold(text)) or speaks_of_a_series(text):
        return None
    edits = []
    if metrics:
        old = list(_METRIC.finditer(_fold(text)))
        if len(old) != 1:
            return None
        edits.append((*old[0].span(), _metric_name(metrics[0])))
    if channels:
        old = list(_CHANNEL_MENTION.finditer(text))
        if len(old) != 1 or _NOT_ONE_CHANNEL.search(_fold(text)):
            return None  # chưa có kênh nào thì đây là thêm bộ lọc, không phải đổi
        edits.append((*old[0].span(), canonical_channel(channels[0][0])))
    if all(_fold(text[start:end]) == _fold(new) for start, end, new in edits):
        return None
    for start, end, new in sorted(edits, reverse=True):
        text = text[:start] + new + text[end:]
    return [*text.split("\n"), *(period[0] for period in periods)]
