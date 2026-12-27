"""Tách số tiền Manager muốn cộng / trừ khỏi câu hỏi, bằng code (Khuê 2026-12-25; AR12 N83).

    "Tính chi phí quảng cáo tháng 10/2026 trừ đi 20 triệu ngân sách dự phòng."
        → câu cho Planner: "Tính chi phí quảng cáo tháng 10/2026."
        → ManagerAmount(subtract, 20000000, "ngân sách dự phòng")

LLM không thấy phép tính nên không thể bỏ quên hay tính sai nó; code gắn lại vào plan (`with_manager_amount`). Chỉ nhận dạng
đơn giản: 1 số tiền, lên 1 con số tiền, của 1 kỳ. Đọc không chắc → trả nguyên câu, guard `arithmetic_adjustment` từ chối.
"""

import logging
import re
from decimal import Decimal

from src.agents.capability_parameters import MONEY_UNITS
from src.agents.planner_channels import _mentioned_channels, unavailable_channels
from src.agents.planner_metrics import named_metrics
from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import COMPARE_WORDS, _strip_accents
from src.agents.query_registry import METRIC_REGISTRY, PlannerIntent
from src.models.manager_amount import ManagerAmount
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")

AMOUNT_NOT_SUPPORTED = "Chỉ cộng / trừ được một số tiền vào một con số chi phí hoặc doanh thu của một kỳ."

# Mọi regex dưới đây chạy trên bản bỏ dấu, chữ thường, dài đúng bằng câu gốc → vị trí khớp cắt được câu gốc.
_UNITS = {_strip_accents(unit): value for unit, value in MONEY_UNITS.items()} | {"ti": 1_000_000_000, "d": 1}
_UNIT = rf"(?:{'|'.join(_UNITS)}|%)(?!\w)"
_DECIMAL = r"\d+(?:[.,]\d+)?"
# Cần số + đơn vị tiền / % (hoặc số đủ lớn viết liền "20.000.000"), nên "trừ Email", "trừ 2 chiến dịch" không khớp.
ADJUSTMENT = re.compile(
    r"(?<!\w)(?P<op>khau\s+tru|tru|bot|cong)(?:\s+(?:di|them|ra|vao))?\s+(?:"
    rf"(?P<range>{_DECIMAL}\s*(?:-|–|den|toi)\s*{_DECIMAL}\s*{_UNIT})"
    rf"|(?P<number>\d{{1,3}}(?:[.,]\d{{3}})+(?![.,]?\d)|{_DECIMAL})\s*(?P<unit>{_UNIT})"
    r"|(?P<bare>\d{1,3}(?:[.,]\d{3}){2,}|\d{6,})(?![\w.,]*\d))"
)
_GROUPED = re.compile(r"\d{1,3}(?:[.,]\d{3})+")
_HALF = re.compile(r"\s+ruoi(?!\w)")
_CURRENCY = re.compile(r"\s*(?:dong|vnd|d)(?!\w)")
# "tổng cộng 20 triệu" không phải phép cộng; "không trừ", "đã trừ 20 triệu" không rõ có tính hay chưa.
_DOUBTFUL_LEAD = re.compile(r"(?<!\w)(?:tong|khong|ko|chua|(?<!sau khi )da|dung|duoc|bi|hoac)\s+(?:can\s+|phai\s+)?$")
_PERIOD = r"(?:(?:thang|tuan|quy|nam|ngay)\s*\d|[tq]\d{1,2}(?!\w)|\d)"
_HAS_PERIOD = re.compile(rf"(?<!\w){_PERIOD}")
# Chữ gọi tên số tiền dừng ở dấu câu, ở kỳ, hoặc ở vế khác của câu.
_NOTE_END = re.compile(
    rf"[,;:?!()]|\.(?=\s|$)|\s(?=(?:(?:trong|cua|o|vao|tu)\s+)?{_PERIOD})"
    r"|\s(?=(?:thi|roi|va|nhung|neu|con lai|con bao nhieu|la bao nhieu|so voi)(?!\w))"
)
_NOTE_LEAD = re.compile(r"^(?:cua|cho|de|la)\s+")
_POLITE_TAIL = re.compile(r"(?:\s+(?:a|nhe|nha|nhi|vay|voi|di|gium|giup(?:\s+(?:toi|minh|em|anh|chi))?))+$")
# Trừ cho từng thứ = nhiều con số.
_PER_ITEM = re.compile(r"(?<!\w)(?:moi|tung|chien dich|campaign|camp|kenh)(?!\w)|/")
# "trừ 20 triệu khỏi / vào / từ <chỉ số>": phần sau là của câu hỏi.
_TARGET = re.compile(rf"^\s*(?:khoi|vao|tu)\s+(?!{_PERIOD})(?:(?:ket qua|con so|tong(?: so)?|so)(?:\s+(?:do|nay))?(?!\w)\s*)?")
_HEAD_JOINT = re.compile(r"(?:(?:^|[\s,;]+)(?:sau khi(?: da)?|roi|va|xong|nhung|thi|neu|khi|hay))*[\s,;]*$")
_REST_JOINT = re.compile(r"^\s*(?:thi\s+)?(?:con(?:\s+lai)?\s+(?=bao nhieu))?")
_OTHER_SHAPE = re.compile(rf"(?<!\w)(?:roas|{_strip_accents(COMPARE_WORDS)})(?!\w)")
_CAMPAIGNS = re.compile(r"(?<!\w)(?:chien dich|campaign|camp|(?:tung|theo) kenh)(?!\w)")  # hỏi theo nhóm: không có 1 con số để cộng / trừ
_M_CHIP = re.compile(r"Đúng, (?P<number>[\d.,]+)m là [\d.,]+ triệu")  # guard money_m_unit.M_UNIT_CHIP

_MAX_WORDS = 8
_MAX_NOTE = 60
_MAX_AMOUNT = Decimal(10) ** 15


def fold(text: str) -> str:
    """Bản bỏ dấu, chữ thường; cùng độ dài với ``text`` (NFC) trừ chữ lạ như Hangul."""
    return _strip_accents(text).lower()


def _value(match: re.Match[str], line: str) -> Decimal | None:
    """Số tiền VND, hoặc None khi có 2 cách đọc ("1.500 triệu", "20 ngân sách")."""
    if match["bare"]:
        return Decimal(re.sub(r"[.,]", "", match["bare"]))
    if match["range"] or match["unit"] == "%":
        return None
    if match["unit"] == "ngan" and re.match(r"\s*s[aá]ch", line[match.end():], re.IGNORECASE):
        return None
    factor = _UNITS[match["unit"]]
    if _GROUPED.fullmatch(match["number"]):
        return Decimal(re.sub(r"[.,]", "", match["number"])) if factor == 1 else None
    value = Decimal(match["number"].replace(",", ".")) * factor
    return value.quantize(Decimal(1)) if value == value.to_integral_value() else None


def _note(clause: str) -> tuple[str | None, bool]:
    """(chữ gọi tên số tiền, đọc được không)."""
    text = " ".join(clause.split())
    if lead := _NOTE_LEAD.search(fold(text)):
        text = text[lead.end():]
    if tail := _POLITE_TAIL.search(" " + fold(text)):
        text = text[:max(tail.start() - 1, 0)]
    if not text:
        return None, True
    readable = (
        len(text) <= _MAX_NOTE and len(text.split()) <= _MAX_WORDS and not _PER_ITEM.search(fold(text))
        and not _mentioned_channels(text) and not unavailable_channels(text)
    )
    return text, readable


def _read(line: str) -> tuple[str, ManagerAmount] | None:
    folded = fold(line)
    matches = list(ADJUSTMENT.finditer(folded))
    if len(matches) != 1 or len(folded) != len(line):
        return None
    [match] = matches
    amount, end = _value(match, line), match.end()
    if amount is None or _DOUBTFUL_LEAD.search(folded[:match.start()]):
        return None
    if half := _HALF.match(folded, end):  # "1 tỷ rưỡi"
        amount, end = amount + Decimal(_UNITS.get(match["unit"], 0)) / 2, half.end()
    if currency := _CURRENCY.match(folded, end):
        end = currency.end()
    if not 0 < amount <= _MAX_AMOUNT or re.match(r"\s*\d", folded[end:]):  # "1 tỷ 200 triệu"
        return None

    head = line[:_HEAD_JOINT.search(folded[:match.start()]).start()]
    if target := _TARGET.match(folded[end:]):
        note, rest = None, line[end + target.end():]
        if named_metrics(head) and named_metrics(rest):
            return None
    else:
        stop = _NOTE_END.search(folded, end)
        cut = stop.start() if stop else len(line)
        note, readable = _note(line[end:cut])
        rest = line[cut:]
        if not readable or (note and named_metrics(note) and not named_metrics(head + " " + rest)):
            return None
    if _HAS_PERIOD.search(fold(head)) and _HAS_PERIOD.search(fold(rest)):
        return None  # số tiền của kỳ khác, hoặc chỉ tính vào 1 trong 2 kỳ
    joint = _REST_JOINT.match(fold(rest))
    rest = ("là " if "con" in joint[0] else "") + rest[joint.end():]
    question = f"{head} {rest}" if head and rest and not re.match(r"[,.;:?!]", rest) else f"{head}{rest}"
    question = question.strip(" ,;")
    if not re.search(r"[^\W\d_]", question) or _OTHER_SHAPE.search(fold(question)):
        return None
    return question, ManagerAmount(op="add" if match["op"] == "cong" else "subtract", amount=amount, note=note)


def split_manager_amount(question: str) -> tuple[str, ManagerAmount | None]:
    """Return the question without the Manager's amount, and that amount.

    Args:
        question: Normalized question; line 1 is what the Manager asked, the next lines are clarification answers.

    Returns:
        ``(question, None)`` unchanged when there is no such amount or it cannot be read for sure.
    """
    line, *answers = question.split("\n")
    # "trừ 5m" → money_m_unit hỏi lại; Manager bấm "Đúng, 5m là 5 triệu" thì từ đây coi như câu gốc viết "5 triệu".
    for index, answer in enumerate(answers):
        if chip := _M_CHIP.fullmatch(answer.strip()):
            spelled = re.sub(rf"(?<![\w.,]){re.escape(chip['number'])}\s*m(?!\w)", f"{chip['number']} triệu", line, flags=re.IGNORECASE)
            if ADJUSTMENT.search(fold(spelled)):
                line, answers = spelled, answers[:index] + answers[index + 1:]
                question = "\n".join([line, *answers])
                break
    read = _read(line)
    if read is None:
        return question, None
    logger.info("planner_manager_amount op=%s", read[1].op)
    return "\n".join([read[0], *answers]), read[1]


def with_manager_amount(analysis: PlannerAnalysis, amount: ManagerAmount | None, question: str) -> PlannerAnalysis:
    """Gắn phép tính vào bản đọc của Planner; câu không ra 1 con số tiền → từ chối, không âm thầm bỏ phép tính.

    Args:
        analysis: Kết quả Planner cho câu đã tách phép tính.
        amount: None = câu không có phép tính, trả nguyên ``analysis``.
        question: Câu đã tách, để biết Manager có hỏi theo từng chiến dịch không.
    """
    if amount is None:
        return analysis
    if analysis.status == PlannerStatus.READY:
        return _one_number(analysis, amount, question)
    if analysis.proposed is not None:
        candidate = _one_number(analysis.proposed, amount, question)
        return analysis.with_proposal(candidate) if candidate.status == PlannerStatus.READY else candidate
    return analysis


def _one_number(analysis: PlannerAnalysis, amount: ManagerAmount, question: str) -> PlannerAnalysis:
    if (
        analysis.intent != PlannerIntent.QUERY_METRIC or len(analysis.metrics) != 1
        or METRIC_REGISTRY[analysis.metrics[0]].inputs or _CAMPAIGNS.search(fold(question))
    ):
        return PlannerAnalysis.unsupported(AMOUNT_NOT_SUPPORTED)
    # Cộng / trừ vào 1 con số: LLM để `campaign` hay để trống thì vẫn là số tổng.
    return analysis.model_copy(update={"metric_scope": "total"}).with_amount(amount)
