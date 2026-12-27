"""Planner: "chi phí theo từng kênh", "kênh nào tốn nhất" → one number per channel (``metric_scope = "channel"``).

The words are read by code, never by the LLM: its prompt and schema still offer only campaign / total (a new
choice there makes near questions flaky, IDEAS 2026-12-21). It reads "chiến dịch nào" where the question says "kênh nào".
Marketing rows already carry the channel of each campaign, so ``metric_evidence`` adds the same approved rows up per
channel, for every intent but UC03; no new SQL.
"""

import re
from collections.abc import Iterable

from src.agents.capability_parameters import RankingParameters
from src.agents.planner_channels import SALES_CHANNEL_FILTER_MESSAGE
from src.agents.planner_metrics import _sales_only, named_metrics
from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import _CHANNEL_MENTION, _strip_accents
from src.agents.question_aliases import CHANNEL_DISPLAY
from src.agents.refusals import NOT_IN_EACH_CHANNEL, NOT_PER_CHANNEL, matched_words, refuse

# "moi kenh" (không dấu) là "mọi" hay "mỗi" thì không biết → không nhận, giữ nghĩa cũ (tổng mọi kênh).
_EACH = re.compile(r"(?<!\w)(?:(?:theo\s+)?(?:từng|tung|mỗi)|theo\s+(?:các|cac))\s+(?:kênh|kenh|channels?)(?!\w)", re.IGNORECASE)
_BY = re.compile(r"(?<!\w)(?:theo\s+(?:kênh|kenh)|(?:by|per|each)\s+channels?)(?!\w)", re.IGNORECASE)
# "kênh nào", "top 2 kênh", "xếp hạng (chi phí) các kênh": kênh là thứ được hỏi. "bất kỳ / không loại kênh nào" thì không.
_WHICH = re.compile(
    r"(?<!\w)(?<!bất kỳ )(?<!bat ky )(?<!loại )(?<!loai )(?<!trừ )(?<!tru )(?<!bỏ )(?<!bo )"
    r"(?:(?P<nao>kênh|kenh|channel)(?:\s+(?:quảng cáo|quang cao|ads|qc))?\s+(?:nào|nao)|which\s+(?P<which>channels?)"
    r"|(?:top|bottom)\s+(?:\d{1,2}\s+)?(?P<top>kênh|kenh|channels?)"
    r"|(?:xếp\s+hạng|xep\s+hang|rank)(?!\w)[^.;?\n]{0,60}?(?<!\w)(?P<list>(?:\d{1,2}|các|cac|từng|tung|mọi|theo)\s+(?:kênh|kenh|channels?)))(?!\w)",
    re.IGNORECASE,
)
_CAMPAIGN = re.compile(r"(?<!\w)(?:chiến\s+dịch|chien\s+dich|campaigns?|camps?)(?!\w)", re.IGNORECASE)
# Ba mẫu dưới chạy trên bản bỏ dấu.
_RANKED = re.compile(r"(?<!\w)(?:nhat|top|bottom|xep hang)(?!\w)", re.IGNORECASE)
_HIGHEST = re.compile(r"(?<!\w)(?:cao nhat|lon nhat|giam dan|(?:nhieu|(?:ton|ngon|dot)(?! it ))(?: \w+){0,4} nhat)(?!\w)", re.IGNORECASE)
_LOWEST = re.compile(r"(?<!\w)(?:thap nhat|nho nhat|tang dan|bottom|it(?: \w+){0,4} nhat(?! \d))(?!\w)", re.IGNORECASE)
_COUNT = re.compile(r"(?<!\w)(?:top|bottom|xep hang)\s+(\d{1,2})(?!\w)|(?<!\w)(\d{1,2})\s+(?:kenh|channels)(?!\w)", re.IGNORECASE)
_CHANGE = re.compile(r"(?<!\w)(?:tang|giam|so voi|thay doi|chenh)(?!\w)", re.IGNORECASE)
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


def asks_which_channel(question: str) -> bool:
    """Return whether channels are what the question ranks or filters ("kênh nào chi trên 300 triệu", "top 2 kênh")."""
    line = question.split("\n", 1)[0]
    return bool(_WHICH.search(line)) and not _CAMPAIGN.search(line)


def per_channel(question: str) -> bool:
    """Return whether every number of the answer belongs to a channel; a question that also names campaigns stays per campaign."""
    line = question.split("\n", 1)[0]
    return not _CAMPAIGN.search(line) and (splits_by_channel(line) or asks_which_channel(line))


def as_campaign_question(question: str) -> str:
    """Return the text for the LLM: "kênh nào tốn nhất" → "chiến dịch nào tốn nhất", other questions unchanged.

    It knows how to rank and filter campaigns and refuses or asks back when the word is "kênh" (0/5 on 2026-12-27).
    "xếp hạng các kênh" names no count, which it would ask for: the text gets one.
    """
    if not asks_which_channel(question):
        return question
    line, *answers = question.split("\n")
    match = _WHICH.search(line)
    group = match.lastgroup
    words = "chiến dịch"
    if group == "list" and not match[group][0].isdigit():
        words = f"{len(CHANNEL_DISPLAY)} chiến dịch" + ("" if _direction(line) else " cao nhất")
    elif group == "list":
        words = f"{match[group].split()[0]} chiến dịch"
    return "\n".join([line[:match.start(group)] + words + line[match.end(group):], *answers])


def _direction(question: str) -> str | None:
    text = _strip_accents(question)
    highest, lowest = bool(_HIGHEST.search(text)), bool(_LOWEST.search(text))
    return None if highest == lowest else "desc" if highest else "asc"


def channel_ranking(question: str) -> RankingParameters | None:
    """Return how to rank the channels; None when the direction is not said ("kênh nào hiệu quả nhất").

    No count means every channel, also for "kênh nào … nhất": two channels with the same value are then both seen.
    "top 2 kênh" and "xếp hạng các kênh" without a direction are highest first.
    """
    text = _strip_accents(question)
    counts = {int(a or b) for a, b in _COUNT.findall(text)}
    match = _WHICH.search(question)
    direction = _direction(question) or ("desc" if match and match.lastgroup in {"top", "list"} else None)
    if direction is None or len(counts) > 1 or 0 in counts:
        return None
    return RankingParameters(limit=counts.pop() if counts else len(CHANNEL_DISPLAY), direction=direction)


def without_split_words(question: str) -> str:
    """Return the question without its "theo từng kênh" words, unchanged when it does not ask per channel."""
    return _BY.sub(" ", _EACH.sub(" ", question)) if splits_by_channel(question) else question


def channel_split_issue(question: str, metrics: Iterable[str] = ()) -> PlannerAnalysis | None:
    """Refuse a per-channel question the table cannot answer: Sales has no channel; no shares, days, cost per order, or
    campaigns ranked inside each channel.

    Runs before the LLM (guard ``channel_split``: it asks back in circles on these, eval/channels T01 T02 T04) and again
    with the ``metrics`` the LLM read.
    """
    line = question.split("\n", 1)[0]
    split = splits_by_channel(line)
    if split and _CAMPAIGN.search(line) and _RANKED.search(_strip_accents(line)):
        return refuse(NOT_IN_EACH_CHANNEL, [match[0] for match in [*_EACH.finditer(line), *_BY.finditer(line)][:1]])
    if not split and not asks_which_channel(line):
        return None
    if _sales_only(metrics or named_metrics(line)):
        return PlannerAnalysis.unsupported(SALES_CHANNEL_FILTER_MESSAGE)
    words = matched_words(_BEYOND, line)
    if _CHANGE.search(_strip_accents(line)):  # "tăng bao nhiêu %": bảng có đủ số 2 kỳ, như câu hỏi theo chiến dịch
        words = [word for word in words if word != "%" and _strip_accents(word).casefold() != "phan tram"]
    return refuse(NOT_PER_CHANNEL, words) if words else None
