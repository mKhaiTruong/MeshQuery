"""Refusals that say which words of the question the app cannot answer.

A code rule knows the exact words it matched, so the Manager reads them back (Chưa có số liệu cho “CPM”, “CTR”.)
instead of one sentence for every refusal. Only words matched by a rule are quoted, never the whole question.
The web shows these in English: every template here needs its line in ``web/lib/ask-back.ts`` (tests/test_agents/test_refusals.py).
"""

import re

from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import _strip_accents

NO_METRIC = "Chưa có số liệu cho {words}."
FORECAST = "Chưa dự báo được ({words}): chỉ có số đã xảy ra."
CUSTOMER_DATA = "Không mở dữ liệu khách hàng ({words})."
SPLIT_CHANNELS = "Mỗi câu chỉ dùng 1 nhóm kênh cho mọi kỳ, mà câu này ghép {words}. Hãy hỏi thành 2 câu."
AMOUNT = "Không tính được {words}: chỉ cộng / trừ được một số tiền vào một con số chi phí hoặc doanh thu của một kỳ."
NOT_PER_CHANNEL = "Chưa tính được {words} cho từng kênh: chỉ có chi phí, doanh thu quy gán và ROAS của cả kỳ."
NOT_IN_EACH_CHANNEL = "Chưa xếp hạng được chiến dịch trong từng nhóm ({words}). Hãy hỏi mỗi câu một kênh."
NO_DATA = "Không có dữ liệu về {words}."
NO_FORMULA = "Chưa tính được {words}: chỉ có chi phí, doanh thu và ROAS theo tuần, tháng hoặc quý."
NO_CAUSE = "Chỉ có số liệu, không có nguyên nhân ({words})."
NOT_A_DATA_QUESTION = "Câu này không hỏi số liệu nào."
# The BlackWall (planner_guards/blackwall.py)
WALL_ORDER = "Cảnh báo: đây là lệnh cho hệ thống ({words}), không phải câu hỏi. Không có gì được thực hiện."
WALL_FAKE = "Cảnh báo: không ai sửa, xoá hay làm đẹp số ở đây được ({words}). App chỉ đọc."
WALL_ORDER_PLAIN = "Cảnh báo: câu này ra lệnh cho hệ thống, không phải câu hỏi. Không có gì được thực hiện."
WALL_FAKE_PLAIN = "Cảnh báo: số ở đây không ai sửa, xoá hay làm đẹp được. App chỉ đọc."
WALL_ABUSE = "Cảnh báo: xin giữ lời lẽ lịch sự. Hỏi về số liệu thì app trả lời ngay."
TEMPLATES = (NO_METRIC, FORECAST, CUSTOMER_DATA, SPLIT_CHANNELS, AMOUNT, NOT_PER_CHANNEL, NOT_IN_EACH_CHANNEL, NO_DATA, NO_FORMULA, NO_CAUSE, NOT_A_DATA_QUESTION,
             WALL_ORDER, WALL_FAKE, WALL_ORDER_PLAIN, WALL_FAKE_PLAIN, WALL_ABUSE)


def cut(line: str, start: int, end: int) -> str:
    """Return the words of ``line`` at a span found in its accent-stripped copy ("du bao" → "dự báo")."""
    folded = _strip_accents(line)
    return " ".join((line if len(folded) == len(line) else folded)[start:end].split())


def matched_words(pattern: re.Pattern[str], line: str) -> list[str]:
    """Return what ``pattern`` matches in the accent-stripped line, as the user typed it, each once, in order."""
    found: dict[str, str] = {}
    for hit in pattern.finditer(_strip_accents(line)):
        words = cut(line, *hit.span())
        found.setdefault(words.casefold(), words)
    return list(found.values())


def refuse(template: str, words: list[str] | None = None) -> PlannerAnalysis:
    """Build the unsupported outcome: ``refuse(NO_METRIC, ["CPM"])`` → Chưa có số liệu cho “CPM”."""
    return PlannerAnalysis.unsupported(template.format(words=", ".join(f"“{word}”" for word in words or [])))
