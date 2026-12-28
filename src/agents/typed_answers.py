"""A typed answer that says exactly one of the buttons just offered counts as pressing that button.

The app asks "ROAS đối soát hay báo cáo?" and the Manager types "đối soát đi". Appended to the question as typed, that line names no
metric in full, so the same question came back: 10 of 13 clear answers got nowhere (poc/2026-12-27-messy-answers, real LLM).

Strict on purpose: every word has to be understood. One word left over ("báo cáo sai rồi", "đối soát là gì", "không phải tháng 9")
or two buttons that fit → the answer stays as typed and takes the old path. No LLM call here.
"""

import logging
import re

from src.agents.planner_metrics import named_metrics
from src.agents.planner_patterns import _strip_accents
from src.agents.whole_question import with_dropped_channel
from src.models.schemas import ClarificationAnswer, Error

logger = logging.getLogger("ai20k.planner")

# Mọi mẫu dưới đây chạy trên chữ thường đã bỏ dấu (`_fold`), mỗi ký tự vẫn ở đúng chỗ cũ.
_BEFORE = re.compile(r"(?<!\w)(?:cho|minh|toi|em|anh|chi|ban|xem|lay|chon|la|cai|loai|thoi)(?!\w)|[\s,.!:]+")
# Đứng sau thì ít chữ hơn: "báo cáo cho tôi" là bảo app báo cáo, không phải chọn ROAS báo cáo; "tháng này" không phải nút nào.
_AFTER = re.compile(r"(?<!\w)(?:ay|do|di|nhe|nha|a|oi|ban|em|anh|chi|thoi)(?!\w)|[\s,.!:]+")
# Bỏ dấu làm trùng chữ: "dùng" / "đừng", "thằng" / "tháng" → đổi thành từ đệm dài bằng nhau trước khi bỏ dấu.
_KEEP_ACCENT = ((re.compile(r"(?<!\w)dùng(?!\w)", re.IGNORECASE), "cái "), (re.compile(r"(?<!\w)thằng(?!\w)", re.IGNORECASE), "cái  "))
_ROAS, _REVENUE = r"roas\s+", r"(?:doanh\s+thu|d\.?t(?:hu)?)\s+"
_RECONCILED = r"(?:doi\s+soat|ds|thuc\s+te)"
_SHORT_NAMES = {
    "ad_spend": r"(?:chi\s+phi|cp)(?:\s+(?:quang\s+cao|qc))?",
    "attributed_revenue": rf"(?:{_REVENUE})?(?:quy\s+gan|qg)(?:\s+(?:quang\s+cao|qc))?",
    "reconciled_revenue": rf"(?:{_REVENUE})?{_RECONCILED}|{_REVENUE}that",
    "reported_roas": rf"(?:{_ROAS})?(?:bao\s+cao|bc)",
    "reconciled_roas": rf"(?:{_ROAS})?{_RECONCILED}|{_ROAS}that",
}
# Được đứng cạnh tên chỉ số: kỳ và kênh. Chúng ở lại trong câu, chỉ tên chỉ số được viết đủ chữ.
_PERIOD = r"(?:thang\s*|t)\d{1,2}(?:\s*/\s*\d{4})?|tuan\s*\d{1,2}(?:\s*/\s*\d{4})?|quy\s*[1-4](?:\s*/\s*\d{4})?"
_KEPT = re.compile(rf"(?<!\w)(?:{_PERIOD}|facebook|fb|google|gg|tiktok|tt|email)(?!\w)")
_METRIC_BUTTON = re.compile(r"Dùng (.+)\.")
_PERIOD_BUTTON = re.compile(r"(Tháng|Tuần|Quý) (\d{1,2})/(\d{4})")
_PERIOD_ANSWER = re.compile(r"(thang|tuan|quy|t(?=\d))\s*(?:(\d{1,2})(?:\s*/\s*(\d{4}))?)?")
_KINDS = {"Tháng": ("thang", "t"), "Tuần": ("tuan",), "Quý": ("quy",)}
_RANK_BUTTON = re.compile(r"(\d+) chiến dịch (cao|thấp) nhất")
_RANK_ANSWER = re.compile(r"(?:top\s*)?(\d{1,3})(?:\s*(?:chien\s*dich|campaigns?|camps?))?(?:\s*(cao|thap)\s*nhat)?")
_YES = re.compile(r"(?:(?:u|uh|um|da|vang|ok|oke|okie|okay|dung|phai|chuan|yes|yep|dong y)(?:\s+(?:roi|vay))?[\s,.!]*)+")


def _fold(text: str) -> str:
    return _strip_accents(text).lower()


def as_pressed(answer: ClarificationAnswer, asked: Error, *, can_confirm: bool) -> ClarificationAnswer:
    """The button press a typed answer to ``asked`` stands for, else ``answer`` itself. ``can_confirm``: the ticket holds a proposal ("Ý bạn là …?")."""
    if answer.choice is None:
        return answer
    if can_confirm and says_yes(answer.choice):
        return ClarificationAnswer(confirm=True)
    choice = as_button(answer.choice, asked.suggestions or [])
    if can_confirm and asked.proposal is not None:
        choice = with_dropped_channel(choice, asked.proposal.slots)
    return ClarificationAnswer(choice=choice)


def says_yes(answer: str) -> bool:
    """ "ừ", "ok đúng rồi": a bare yes and nothing else."""
    return "đừng" not in answer.lower() and bool(_YES.fullmatch(_fold(answer).strip()))


def as_button(answer: str, buttons: list[str]) -> str:
    """Return the button ``answer`` means, ``answer`` with the metric's full name in it, or ``answer`` itself.

    Args:
        answer: What the Manager typed (or the button they pressed: it comes back unchanged).
        buttons: ``error.suggestions`` of the question being answered. Prompts among them match nothing.

    Examples, after "ROAS đối soát hay báo cáo?": "đối soát đi" → "Dùng ROAS đối soát."; "báo cáo, chỉ facebook" → "ROAS báo cáo, chỉ
    facebook"; "đối soát là gì" → unchanged.
    """
    if answer in buttons or "?" in answer:
        return answer
    folded = answer
    for word, same_length in _KEEP_ACCENT:
        folded = word.sub(same_length, folded)
    folded = _fold(folded)
    if len(folded) != len(answer):
        return answer
    choices = [button for button in buttons if any(p.fullmatch(button) for p in (_METRIC_BUTTON, _PERIOD_BUTTON, _RANK_BUTTON))]
    read = _metric(answer, folded, choices) or _period(folded, choices) or _ranking(folded, choices)
    if read is None and len(choices) == 1 and says_yes(answer):
        read = choices[0]
    if read is None:
        return answer
    logger.info("planner_typed_answer read_as_button=%s", read in buttons)
    return read


def _only_filler(before: str, after: str) -> bool:
    return not _BEFORE.sub("", before) and not _AFTER.sub("", after)


def _metric(answer: str, folded: str, buttons: list[str]) -> str | None:
    found = []
    for button in buttons:
        if not (name := _METRIC_BUTTON.fullmatch(button)):
            continue
        metrics = named_metrics(name[1])
        short = _SHORT_NAMES.get(*metrics) if len(metrics) == 1 else None  # nút nói cả 2 chỉ số: không chữ ngắn nào chỉ riêng nó
        if short:
            found += [(button, name[1], match) for match in re.finditer(rf"(?<!\w)(?:{short})(?!\w)", folded)]
    if len(found) != 1:
        return None
    [(button, name, match)] = found
    before, after = folded[:match.start()], folded[match.end():]
    if _only_filler(before, after):
        return button
    return answer[:match.start()] + name + answer[match.end():] if _only_filler(_KEPT.sub("", before), _KEPT.sub("", after)) else None


def _period(folded: str, buttons: list[str]) -> str | None:
    said = _PERIOD_ANSWER.search(folded)
    if said is None or not _only_filler(folded[:said.start()], folded[said.end():]):
        return None
    kind, number, year = said.groups()
    fits = [
        button for button in buttons if (offered := _PERIOD_BUTTON.fullmatch(button)) and kind in _KINDS[offered[1]]
        and (number is None or int(number) == int(offered[2])) and year in (None, offered[3])
    ]
    return fits[0] if len(fits) == 1 else None


def _ranking(folded: str, buttons: list[str]) -> str | None:
    offered = [match for button in buttons if (match := _RANK_BUTTON.fullmatch(button))]
    said = _RANK_ANSWER.fullmatch(" ".join(_AFTER.sub(" ", _BEFORE.sub(" ", folded)).split())) if offered else None
    if said is None or not 1 <= int(said[1]) <= 100:
        return None
    ways = {"cao" if said[2] == "cao" else "thấp"} if said[2] else {match[2] for match in offered}
    return f"{int(said[1])} chiến dịch {ways.pop()} nhất" if len(ways) == 1 else None
