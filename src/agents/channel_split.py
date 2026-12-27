"""Planner: "chi phí theo từng kênh" → one number per channel (``metric_scope = "channel"``).

The words are read by code, never by the LLM: its prompt and schema still offer only campaign / total (a new
choice there makes near questions flaky, IDEAS 2026-12-21). Marketing rows already carry the channel of each
campaign, so ``metric_evidence`` adds the same approved rows up per channel; no new SQL.
"""

import re
from collections.abc import Iterable

from src.agents.planner_channels import SALES_CHANNEL_FILTER_MESSAGE
from src.agents.planner_metrics import _sales_only, named_metrics
from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import _CHANNEL_MENTION
from src.agents.refusals import NOT_PER_CHANNEL, matched_words, refuse

# "moi kenh" (không dấu) là "mọi" hay "mỗi" thì không biết → không nhận, giữ nghĩa cũ (tổng mọi kênh).
_EACH = re.compile(r"(?<!\w)(?:(?:theo\s+)?(?:từng|tung|mỗi)|theo\s+(?:các|cac))\s+(?:kênh|kenh|channels?)(?!\w)", re.IGNORECASE)
_BY = re.compile(r"(?<!\w)(?:theo\s+(?:kênh|kenh)|(?:by|per|each)\s+channels?)(?!\w)", re.IGNORECASE)
_LIST = re.compile(r"\s*(?:,|&|và|va|với|voi|and)\s*", re.IGNORECASE)
# Phần trăm, theo ngày / cuối tuần, tiền trên mỗi đơn: bảng theo kênh không trả lời được các ý này. "50%" là ngưỡng, không phải tỉ trọng.
_BEYOND = re.compile(
    r"(?<!\d)(?<!\d )%|(?<!\w)(?:phan\s+tram|t[iy]\s+(?:trong|phan)|share|cuoi\s+tuan|ngay\s+thuong|weekends?|weekdays?"
    r"|(?:tung|moi|theo|per|by)\s+(?:ngay|day)|(?:tren\s+)?(?:moi|per)\s+(?:don|order)s?)(?!\w)",
    re.IGNORECASE,
)


def splits_by_channel(question: str) -> bool:
    """Return whether the question asks for one number per channel.

    "theo từng kênh", "mỗi kênh", "theo kênh", "by channel" → True. One channel right after the words is a
    filter ("theo kênh Facebook", "mỗi kênh email" = only that one) → False; a list of them ("từng kênh
    Facebook, Google") is still a split.
    """
    for match in [*_EACH.finditer(question), *_BY.finditer(question)]:
        named = _CHANNEL_MENTION.match(question, re.compile(r"\s*:?\s*").match(question, match.end()).end())
        if named is None:
            return True
        joined = _LIST.match(question, named.end())
        if joined is not None and _CHANNEL_MENTION.match(question, joined.end()):
            return True
    return False


def without_split_words(question: str) -> str:
    """Return the question without its "theo từng kênh" words, unchanged when it does not ask per channel."""
    return _BY.sub(" ", _EACH.sub(" ", question)) if splits_by_channel(question) else question


def channel_split_issue(question: str, metrics: Iterable[str] = ()) -> PlannerAnalysis | None:
    """Refuse a per-channel question the table cannot answer: Sales has no channel; no shares, days or cost per order.

    Runs before the LLM (guard ``channel_split``: it asks back in circles on these, eval/channels T01 T02 T04) and again
    with the ``metrics`` the LLM read.
    """
    line = question.split("\n", 1)[0]
    if not splits_by_channel(line):
        return None
    if _sales_only(metrics or named_metrics(line)):
        return PlannerAnalysis.unsupported(SALES_CHANNEL_FILTER_MESSAGE)
    words = matched_words(_BEYOND, line)
    return refuse(NOT_PER_CHANNEL, words) if words else None
