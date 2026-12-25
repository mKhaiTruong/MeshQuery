"""Normalizer step: "10/2026" viết không có chữ "tháng" → "tháng 10/2026" (GitHub issue #1).

    "chi phí 10/2026"                → "chi phí tháng 10/2026"
    "từ tháng 8 đến 10/2026", "tháng 8-10/2026" → "… tháng 8 đến tháng 10/2026"
    "từ 8 đến 10/2026", "8, 9 và 10/2026", "tuần 9/2026 so với 10/2026" → giữ nguyên

Sửa mọi kỳ trong câu hoặc không sửa kỳ nào: sửa nửa vời thì "từ 8 đến 10/2026" thành mỗi tháng 10, ra số sai mà không hỏi lại.
Giữ nguyên thì app hỏi lại kỳ như trước.
"""

import re
from unicodedata import normalize

from src.agents.planner_patterns import _strip_accents

# Mọi cụm "số/năm", kể cả cụm không đọc được là tháng ("13/2026"). Đứng sau "/" là đuôi của ngày đầy đủ ("31/10/2026").
_OVER_YEAR = re.compile(r"(?<![\w/.,])(?P<number>\d{1,2})\s*/\s*(?P<year>\d{4})(?![\w/])(?!\.\d)")
_MONTH = re.compile(r"1[0-2]|0?[1-9]")
_YEAR = re.compile(r"20[23]\d")

# Các regex dưới chạy trên bản bỏ dấu, chữ thường, dài đúng bằng câu gốc; chỉ nhìn trong cùng dòng (dòng sau = câu trả lời hỏi lại).
_S = r"[^\S\n]*"
_JOIN = rf"(?:[,\-–—→+&~]|(?:va|voi|vs|so|den|toi|cho|het|hoac|hay|sang|qua|to)(?!\w)\.?){_S}"
_HAS_MONTH_WORD = re.compile(rf"(?<!\w)(?:thang|t){_S}\Z")
_AFTER_MONTH = re.compile(rf"(?<!\w)(?:thang{_S}|t)(?:1[0-2]|0?[1-9]){_S}(?:{_JOIN})+\Z")  # "tháng 8 đến ", "t8-"
_AFTER_NUMBER = re.compile(rf"(?<![\w/.,])t?\d{{1,2}}{_S}(?:{_JOIN})*\Z")  # "8 đến ", "8, 9 và ", "ngày 5 "
_DASH = re.compile(rf"{_S}[-–—]{_S}\Z")
_BEFORE_NUMBER = re.compile(rf"{_S}(?:{_JOIN})+\d{{1,2}}(?!\d|{_S}/)")  # "8/2026 đến 10"
# "tháng" gõ sai và "ngày 5/2026": không chắc là tháng.
_ODD_WORD = re.compile(rf"(?<!\w)(?:thang\w|thnag|tahng|thagn|thag|thg|ngay){_S}\Z")
# Có tuần / quý mang số trong câu thì "10/2026" có thể là tuần 10.
_OTHER_KIND = re.compile(rf"(?<!\w)(?:tuan|week|w|quy|q){_S}(?:\d|i{{1,3}}(?!\w)|iv(?!\w))")


def spell_bare_months(text: str) -> str:
    """Return ``text`` with every bare "MM/YYYY" spelled "tháng MM/YYYY", or unchanged when any of them is unsure."""
    text = normalize("NFC", text)
    folded = _strip_accents(text).lower()
    if len(folded) != len(text):  # chữ lạ làm lệch vị trí
        return text
    bare = [m for m in _OVER_YEAR.finditer(text) if not _HAS_MONTH_WORD.search(folded[:m.start()])]
    if not bare or _OTHER_KIND.search(folded) or not all(_is_month(m, folded) for m in bare):
        return text
    for match in reversed(bare):
        before = text[:match.start()]
        if dash := _DASH.search(before):
            # "tháng 8-10/2026" là tháng 8 ĐẾN tháng 10. "8/2026-10/2026" chỉ cần tách ra, để đoạn "2026-10" không bị đọc thành kỳ ISO.
            joiner = "đến" if _AFTER_MONTH.search(folded[:match.start()]) else "-"
            before = f"{before[:dash.start()]} {joiner} "
        text = f"{before}tháng {int(match['number'])}/{match['year']}{text[match.end():]}"
    return text


def _is_month(match: re.Match[str], folded: str) -> bool:
    if not (_MONTH.fullmatch(match["number"]) and _YEAR.fullmatch(match["year"])):
        return False
    before, after = folded[:match.start()], folded[match.end():]
    if _ODD_WORD.search(before) or _BEFORE_NUMBER.match(after):
        return False
    return bool(_AFTER_MONTH.search(before)) or not _AFTER_NUMBER.search(before)
