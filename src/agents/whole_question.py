"""An answer that is a whole question by itself starts over: it takes the place of the question, it is not joined to it.

App: "Ý bạn là: chi phí quảng cáo tháng 8/2026, chỉ kênh Google?" → the Manager types "chi phí quảng cáo tháng 8/2026". Joined to the
old question, the word Google was still there and the plan still kept only Google, with nothing said: 6 wrong plans in 28 talks
(poc/2026-12-28-whole-question).

Strict on purpose, no LLM call. The line names one metric in full and its period with the year, and every other word in it is
understood. It must also speak of everything the old question limited, or it stays joined: a ranking, an amount, a comparison. A channel
it leaves out has three readings:

- the app had just written that channel in its proposal → left out on purpose (``with_dropped_channel``);
- the old question had no full metric: "roas facebook tháng 10" → "ROAS đối soát tháng 10/2026" only says which ROAS → Facebook stays;
- anything else → the Manager is asked (``dropped_channel_buttons``).
"""

import logging
import re

from src.agents.planner_channels import _channel_scope_chips, _parse_channel_chip
from src.agents.planner_metrics import _metric_label_matches, _metric_text, _metric_vocabulary, named_metrics
from src.agents.planner_models import PlannerTicket
from src.agents.planner_patterns import _CHANNEL_MENTION, COMPARE_WORDS, PERIOD_TOKEN, _strip_accents, folded_regex
from src.agents.planner_periods import ticket_periods
from src.agents.question_aliases import normalize_question
from src.models.schemas import ProposalSlots

logger = logging.getLogger("ai20k.planner")

ALL_CHANNELS = ", tất cả kênh"
# Các mẫu dưới đây chạy trên chữ thường đã bỏ dấu.
_EVERY_CHANNEL = re.compile(r"(?<!\w)(?:tat ca(?: cac)?|moi|toan bo) kenh(?!\w)")
_COMPARES = folded_regex(re.compile(rf"(?<!\w)(?:{COMPARE_WORDS})(?!\w)"))
_CAMPAIGNS = re.compile(r"(?<!\w)(?:top(?: \d{1,3})?|(?:\d{1,3} |cac |nhung |tung )?(?:chien dich|campaigns?|camps?)(?: nao)?|(?:cao|thap|nhieu|it) nhat)(?!\w)")
_MONEY = r"\d[\d.,]*(?: ?(?:trieu|tr|ty|ti|nghin|ngan|k|dong|d|vnd))?"
_LIMIT = re.compile(rf"(?<!\w)(?:tren|duoi|hon|lon hon|nho hon|it nhat|toi da|toi thieu) {_MONEY}(?!\w)")
_AMOUNT = re.compile(r"(?<![\w/])\d[\d.,]* ?(?:trieu|tr|ty|ti|nghin|ngan|k|dong|d|vnd)(?!\w)")
_SERIES = re.compile(r"(?<!\w)(?:tung|theo|moi|hang|xu huong|trend|dien bien|bien dong)(?!\w)")
_CHANNEL_WORDS = re.compile(r"(?<!\w)(?:chi|rieng|khong tinh|khong gom|tru|loai|bo|ngoai)(?: kenh)?\s*$")
_FILLER = re.compile(r"(?<!\w)(?:cho|minh|toi|em|anh|xem|kenh|nhe|nha|a|co|cua|trong|va|la bao nhieu|bao nhieu)(?!\w)|[\s,.?!]+")


def _fold(text: str) -> str:
    return _strip_accents(text).lower()


def _blank(text: str, spans: list[tuple[int, int]]) -> str:
    letters = list(text)
    for start, end in spans:
        letters[start:end] = " " * (end - start)
    return "".join(letters)


def is_whole_question(line: str) -> bool:
    """True for "chi phí quảng cáo tháng 10/2026, chỉ kênh TikTok"; False for "đối soát", "ROAS đối soát tháng 10/2026 là gì"."""
    text = _metric_text(normalize_question(line))
    metrics, labels = _metric_label_matches(text, _metric_vocabulary(None))
    periods = list(PERIOD_TOKEN.finditer(text))
    folded = _fold(text)
    if len(metrics) != 1 or not periods or len(folded) != len(text):
        return False
    try:
        windows, partial, _, _ = ticket_periods(PlannerTicket(question=text), comparing=bool(_COMPARES.search(folded)))
    except (ValueError, OverflowError):
        return False
    if partial or not windows:
        return False
    left = _blank(folded, [*labels, *(period.span() for period in periods)])
    channels = list(_CHANNEL_MENTION.finditer(left))
    if channels:  # chữ lọc phải đứng ngay trước kênh đầu tiên: "chỉ kênh TikTok", "không tính Facebook và Google"
        left = _CHANNEL_WORDS.sub(" ", left[:channels[0].start()]) + _blank(left, [match.span() for match in channels])[channels[0].start():]
    for words in (_EVERY_CHANNEL, _LIMIT, _CAMPAIGNS, _COMPARES):
        left = words.sub(" ", left)
    return not _FILLER.sub("", left)


def _drops_channel(before: str, line: str) -> bool:
    new = normalize_question(line)
    return bool(_CHANNEL_MENTION.search(normalize_question(before))) and not (_CHANNEL_MENTION.search(new) or _EVERY_CHANNEL.search(_fold(new)))


def _drops_other_limit(before: str, line: str) -> bool:
    """True when the old question ranks, filters, compares or adds something ``line`` does not speak of: it may be only an answer."""
    old, new = (_fold(_metric_text(normalize_question(text))) for text in (before, line))
    if any(words.search(old) and not words.search(new) for words in (_CAMPAIGNS, _LIMIT, _AMOUNT, _SERIES, _COMPARES)):
        return True
    return len(_periods(before)) > len(_periods(line))


def _periods(text: str) -> set[str]:
    """The periods a text names, "t10" and "tháng 10/2026" being the same one."""
    return {re.sub(r"\D*(\d+).*", r"\1", match[0], flags=re.DOTALL) for match in PERIOD_TOKEN.finditer(_metric_text(normalize_question(text)))}


def join_answers(question: str, answers: list[str]) -> str:
    """Return the text the Planner reads: the question and one line per answer; an answer that is a whole question starts it over.

    Args:
        question: As first typed.
        answers: What the Manager answered, oldest first.
    """
    lines, waiting = [question], None  # waiting: cả câu mới, còn chờ Manager nói kênh
    for answer in answers:
        before, chip = "\n".join(lines), _parse_channel_chip(answer)
        lines.append(answer)
        if waiting and chip is not None:
            lines = [waiting, answer] if any(chip) else [waiting]
        if not is_whole_question(answer) or _drops_other_limit(before, answer):
            continue
        waiting = answer if _drops_channel(before, answer) else None
        if waiting is None:
            logger.info("planner_whole_question_answer")
            lines = [answer.removesuffix(ALL_CHANNELS)]
    return "\n".join(lines)


def dropped_channel_buttons(question: str) -> list[str]:
    """Return the channel buttons when the newest line restates a full question without the old one's channel, else ``[]``."""
    *before, line = question.split("\n")
    old = "\n".join(before)
    if not before or not named_metrics(old) or not is_whole_question(line) or not _drops_channel(old, line) or _drops_other_limit(old, line):
        return []
    return _channel_scope_chips(old, None, None)


def with_dropped_channel(answer: str, offered: ProposalSlots) -> str:
    """Say "tất cả kênh" for a Manager who retyped the offered sentence without its channel.

    The app has just written "…, chỉ kênh Google?": leaving that out of a whole question is a choice, not an oversight.
    """
    if not (offered.channels or offered.exclude_channels) or _CHANNEL_MENTION.search(answer) or _EVERY_CHANNEL.search(_fold(answer)):
        return answer
    return answer.rstrip(" .?") + ALL_CHANNELS if is_whole_question(answer) else answer
