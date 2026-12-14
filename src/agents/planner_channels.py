"""Planner: planner channels (split from planner.py, which re-exports it)."""

import logging
import re
from collections.abc import Callable, Iterable
from types import MappingProxyType
from unicodedata import normalize

from src.agents.planner_metrics import _sales_only
from src.agents.planner_models import PlannerAnalysis
from src.agents.planner_patterns import (
    _AMBIGUOUS_TT,
    _AMBIGUOUS_TT_SUGGESTION,
    _CHANNEL_MENTION,
    _CHANNEL_SCOPE,
    _EXCLUSION_PREFIX,
    _QUERY_METRIC_COMPATIBILITY_LABELS,
    _keep_tail_regex,
    _strip_accents,
    channel_names_pattern,
)
from src.agents.query_registry import (
    CHANNEL_ALIASES,
    EXCLUSION_CHANNELS,
    UNAVAILABLE_CHANNELS,
    canonical_channel,
    catalog_channel,
)
from src.agents.question_aliases import CHANNEL_DISPLAY
from src.models.schemas import PlannerStatus

logger = logging.getLogger("ai20k.planner")
_CHIP_JOIN, _CHIP_JOIN_LAST = ", ", " và "
_CHANNEL_LIST_SEPARATOR = re.compile(r"\s*(?:,\s*(?:(?:và|and)\s+)?|\b(?:và|and)\s+)")
_UNCERTAIN_SCOPE = re.compile(r"\b(?:không\s+(?:phải\s+)?chỉ|không\s+(?:cần\s+)?loại|not\s+only)\b")
# After a real channel, a non-channel item is an unknown channel only when it is joined by "và"
# ("chỉ TikTok và Zalo") or labelled "kênh" ("chỉ TikTok, kênh Zalo"); other text ends the list.
_JOINED_BY_AND = re.compile(r"\b(?:và|and)\b")
_CHANNEL_LABEL = re.compile(r"(?:các\s+)?(?:kênh|channels?)\b")
# Đuôi giữ lại ngay sau kênh nối "," / "và" trong mệnh đề loại trừ ("không tính Google, Facebook thì giữ"):
# kênh đó được giữ chứ không bị loại → không chắc phạm vi, hỏi lại. Tập dùng chung: bản có dấu cho
# read_channel_scope, bản bỏ dấu (_FOLDED_KEEP_TAIL) cho _unverified_exclude_matches. "thì" đứng trước tùy chọn.
_KEEP_TAILS = (
    "thì giữ", "vẫn giữ", "giữ nguyên", "giữ lại", "để nguyên",
    "thì tính", "vẫn tính", "thì có", "vẫn có", "thì lấy", "vẫn lấy",
)


_KEEP_TAIL = _keep_tail_regex(_KEEP_TAILS)
AVAILABLE_CHANNELS_NOTE = "Dữ liệu hiện có: Facebook, Google, TikTok, Email."
# "x" đứng một mình quá dễ trùng (tên campaign, "x 2"), nên chỉ coi là kênh X khi có từ chỉ kênh đứng trước.
_UNAVAILABLE_X = re.compile(r"(?<!\w)(?:kênh|bên|trên|của|chỉ|riêng|trừ)\s+(x)(?![\w-])", re.IGNORECASE)


def channel_filter_issue(channels: list[str] | None, excluded: list[str] | None) -> PlannerAnalysis | None:
    excluded_keys = set(excluded or [])
    if excluded_keys - EXCLUSION_CHANNELS:
        return PlannerAnalysis(status=PlannerStatus.UNSUPPORTED)
    if {channel.casefold() for channel in channels or []} & excluded_keys:
        return PlannerAnalysis(
            status=PlannerStatus.NEEDS_CLARIFICATION,
            suggestions=["Xác nhận kênh nào cần lấy và kênh nào cần loại trừ. Hai danh sách phải tách biệt."],
        )
    return None


_UNAVAILABLE_NAMES = re.compile(rf"(?<!\w){channel_names_pattern(set(UNAVAILABLE_CHANNELS))}", re.IGNORECASE)


def unavailable_channels(question: str) -> list[str]:
    """List channels the question names that have no data, as the user wrote them.

    Args:
        question: Raw Ticket question.

    Returns:
        Names in order of first appearance, deduplicated ignoring case, e.g.
        ``["Instagram", "Zalo"]`` for "chi phí Instagram và zalo, ZALO tháng 10/2026".
        Empty when every channel mentioned is in the data.
    """
    found = sorted(
        [(match.start(), match[0]) for match in _UNAVAILABLE_NAMES.finditer(question)]
        + [(match.start(1), match[1]) for match in _UNAVAILABLE_X.finditer(question)]
    )
    names: dict[str, str] = {}
    for _, name in found:
        names.setdefault(name.casefold(), name)
    return list(names.values())


SALES_CHANNEL_FILTER_MESSAGE = (
    "Doanh thu đối soát chưa lọc được theo kênh (dữ liệu Sales chưa gắn kênh quảng cáo). "
    "Bỏ điều kiện kênh để xem toàn bộ, hoặc hỏi doanh thu quy gán / ROAS đối soát theo kênh."
)
_METRIC_LABELS = {
    metric: re.compile(rf"(?<!\w)(?:{label})(?!\w)", re.IGNORECASE)
    for metric, label in _QUERY_METRIC_COMPATIBILITY_LABELS.items()
}


def sales_channel_filter_issue(question: str, metrics: Iterable[str] = (), *, filtered: bool = False) -> PlannerAnalysis | None:
    """Refuse early a Sales-only metric with a channel condition (AR12: "doanh thu đối soát … trừ TikTok").

    Sales SQL has no channel column, so the plan builder refuses it anyway; asking channel
    or threshold chips first only leads to the same refusal. Read from the question (the only
    metric label named is Sales-only and a catalog channel is named) or from the LLM answer
    (``metrics`` Sales-only and ``filtered``: it set channels / exclude_channels).
    ``reconciled_roas`` spans Marketing + Sales, so it is never refused here.
    """
    named = {metric for metric, pattern in _METRIC_LABELS.items() if pattern.search(question)}
    from_question = _sales_only(named) and bool(_mentioned_channels(question))
    if from_question or (filtered and _sales_only(metrics)):
        return PlannerAnalysis.unsupported(SALES_CHANNEL_FILTER_MESSAGE)
    return None


def unavailable_channel_message(names: list[str]) -> str:
    """Return the refusal shown when a request names channels without data.

    Example: ``["Zalo"]`` → "Chưa có dữ liệu kênh Zalo. Dữ liệu hiện có: Facebook, Google, TikTok, Email."
    """
    return f"Chưa có dữ liệu kênh {', '.join(names)}. {AVAILABLE_CHANNELS_NOTE}"


def channel_wording_issue(text: str) -> PlannerAnalysis | None:
    """Refuse or ask back when ``text`` names a channel the data cannot answer for.

    Shared by Revise, which reads analyst feedback before any fast path or LLM call.

    Args:
        text: Ticket question or analyst feedback, NFC.

    Returns:
        ``unsupported`` with a reason for a channel without data ("Chỉ lấy Zalo"),
        ``needs_clarification`` for a bare "tt", otherwise None.
    """
    if missing := unavailable_channels(text):
        return PlannerAnalysis.unsupported(unavailable_channel_message(missing))
    if _AMBIGUOUS_TT.search(text):
        return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=[_AMBIGUOUS_TT_SUGGESTION])
    return None


def read_channel_scope(question: str, extra_names: frozenset[str] = frozenset()) -> tuple[set[str], set[str]] | None:
    """Read the include / exclude channel sets stated by explicit, bounded clauses.

    Args:
        question: Raw Ticket question.
        extra_names: Additional casefolded channel names to recognize besides the
            catalog channels, e.g. names the LLM already put in ``channels``.

    Returns:
        ``(include, exclude)`` as casefolded name sets, e.g. ``(set(), {"tiktok"})``
        for "không tính TikTok"; both empty when the question has no channel clause.
        None when the scope is uncertain: hedged wording, a clause without a known
        channel, an unknown name joined to a channel by "và" or labelled "kênh",
        "hoặc", a channel joined by "," or "và" in an exclude clause followed by a keep tail
        ("không tính Google, Facebook thì giữ", see ``_KEEP_TAILS``), two clauses of the same polarity that disagree, or a catalog channel
        or alias ("gg", "fb") mentioned outside any clause. A bare "trừ" without a channel ("trừ đơn hoàn
        hủy") is not a channel clause, and other text after a channel ends the list
        ("chỉ TikTok, ngưỡng 65%").
    """
    question = question.casefold()
    if _UNCERTAIN_SCOPE.search(question):
        return None
    names = re.compile(channel_names_pattern(set(EXCLUSION_CHANNELS) | extra_names))
    expected: dict[str, set[str]] = {"include": set(), "exclude": set()}
    scopes = list(_CHANNEL_SCOPE.finditer(question))
    for index, scope in enumerate(scopes):
        polarity = "exclude" if scope["exclude"] else "include"
        end = scopes[index + 1].start() if index + 1 < len(scopes) else len(question)
        clause = question[scope.end():end]
        first = names.match(clause)
        if first is None:
            # General words such as "cho" also introduce non-channel clauses, and so does a
            # bare "trừ" used as arithmetic ("doanh thu đã trừ đơn hoàn hủy").
            if scope["exclude"] == "trừ" and not scope["label"]:
                continue
            if polarity == "exclude" or scope["label"] or scope["include"].startswith(("chỉ", "riêng", "only")):
                return None
            continue
        clause_channels = {first[0]}
        position = first.end()
        while separator := _CHANNEL_LIST_SEPARATOR.match(clause, position):
            following = names.match(clause, separator.end())
            if following is None:
                # An unknown channel joined by "và" or labelled "kênh" is uncertain; other text ends the list.
                if _JOINED_BY_AND.search(separator[0]) or _CHANNEL_LABEL.match(clause, separator.end()):
                    return None
                break
            # "không tính Google, Facebook thì giữ / Google và Facebook vẫn tính": Facebook được giữ, không loại → hỏi lại.
            if polarity == "exclude" and _KEEP_TAIL.match(clause, following.end()):
                return None
            clause_channels.add(following[0])
            position = following.end()
        if re.match(r"\s+(?:hoặc|or)\b", clause[position:]):
            return None
        if expected[polarity] and expected[polarity] != clause_channels:
            return None
        expected[polarity] = clause_channels
    # Alias ("gg", "fb", "meta"...) cũng là nhắc kênh: "chi phí fb tháng 9/2026" mà không có mệnh đề kênh → hỏi lại.
    mentioned = re.findall(rf"(?<!\w){channel_names_pattern(set(EXCLUSION_CHANNELS) | set(CHANNEL_ALIASES))}", question)
    stated = {canonical_channel(name) for name in expected["include"] | expected["exclude"]}
    if not {canonical_channel(name) for name in mentioned} <= stated:
        return None
    return expected["include"], expected["exclude"]


_EXCLUSION_WORDS = re.compile(rf"(?<!\w)(?:{_EXCLUSION_PREFIX})(?!\w)", re.IGNORECASE)
_OR_WORDS = re.compile(r"(?<!\w)(?:hoặc|or)(?!\w)", re.IGNORECASE)
# "So sánh Google và Facebook", "chi phí từng kênh": hỏi số tách theo kênh, không phải lọc gộp các kênh.
_CHANNEL_COMPARISON = re.compile(
    r"(?<!\w)(?:so\s+sánh|so\s+với|đối\s+chiếu|chênh\s+lệch|vs|versus|(?:từng|mỗi|theo)\s+kênh)(?!\w)",
    re.IGNORECASE,
)
# Cách nói loại trừ ngoài _EXCLUSION_PREFIX ("ngoài Google", "không gồm Google", "Google thì thôi"):
# có từ phủ định trong 3 từ đứng trước, hoặc đuôi phủ định ngay sau (theo _negated của exp/channel-validate).
# "đừng / chớ / miễn lấy email": cấm đoán cũng là phủ định → LLM điền channels=["email"] không được tin là "lấy".
_NEGATION_WORDS = frozenset(
    {"không", "chưa", "chẳng", "đừng", "chớ", "miễn", "ngoài", "khác", "trừ", "bỏ", "loại",
     "except", "excluding", "without"}
)
_NEGATION_WINDOW = 3
_NEGATION_AFTER = re.compile(r"\s*,?\s*(?:thì\s+thôi|khỏi)(?!\w)", re.IGNORECASE)
# Sau một kênh: "với / và / ," rồi tới một từ (để xét có phải tên riêng ngoài catalog như "MySpace").
_JOINED_NAME = re.compile(r"\s*(?:,\s*(?:(?:và|với)\s+)?|\s(?:và|với)\s+)(?=(\w+))", re.IGNORECASE)


def _mentioned_channels(question: str) -> set[str]:
    """Return the catalog channels a question names, aliases included ("gg" → "google")."""
    return {canonical_channel(match[0]) for match in _CHANNEL_MENTION.finditer(question)}


# "2 loại / các loại / hai loại ROAS của Facebook": "loại" là danh từ (kiểu), không phải động từ "loại bỏ" (HO1 K04).
_LOAI_NOUN = re.compile(r"(?<!\w)(?:\d+|các|hai|ba|mấy|những|mọi|cả|2|both)\s+(?:loại|loai)(?!\w)", re.IGNORECASE)


def _negated(question: str, match: re.Match[str]) -> bool:
    """Return whether a channel mention is negated by a nearby word ("không gồm Google", "Google thì thôi")."""
    before = [word.strip(",.;:!?()\"'").casefold() for word in question[:match.start()].split()[-_NEGATION_WINDOW:]]
    return bool(_NEGATION_WORDS.intersection(before) or _NEGATION_AFTER.match(question, match.end()))


def _joined_to_unknown_name(question: str, match: re.Match[str]) -> bool:
    """Return whether a channel is joined by "với / và / ," to a capitalized non-catalog name ("Facebook với MySpace")."""
    joined = _JOINED_NAME.match(question, match.end())
    if joined is None:
        return False
    word_start = joined.end()
    return question[word_start].isupper() and _CHANNEL_MENTION.match(question, word_start) is None


# Từ so sánh ("so sánh / đối chiếu") chỉ là so sánh KÊNH khi câu nhắc ≥ 2 kênh hoặc nói tới kênh khác / tổng.
# "So sánh ROAS Google tháng 10 và tháng 11" (một kênh) là so sánh KỲ của kênh đó (AR12).
_OTHER_CHANNEL_SIDE = re.compile(
    r"(?<!\w)(?:kênh|channels?|tổng|toàn\s+bộ|tất\s+cả|còn\s+lại|khác|các\s+bên)(?!\w)", re.IGNORECASE,
)


def _compares_channels(question: str, mentions: list[re.Match[str]]) -> bool:
    if _CHANNEL_COMPARISON.search(question) is None:
        return False
    named = {canonical_channel(match[0]) for match in mentions}
    return len(named) != 1 or _OTHER_CHANNEL_SIDE.search(question) is not None


def _unverified_include_matches(question: str, included: set[str], excluded: list[str] | None) -> bool:
    """Return whether channels outside any channel clause still match an include-only LLM answer.

    For "team Facebook với TikTok" or "ben google" (no "chỉ / kênh / bên" clause), accept
    the LLM's ``channels`` only when the question has no exclusion word, no hedge
    ("không chỉ"), no "hoặc", no channel comparison ("so sánh Google và Facebook",
    "từng kênh"; one channel with no other side, as in "so sánh ROAS Google tháng 10 và
    tháng 11", compares periods and is allowed), no negated channel mention ("ngoài Google", "Google thì thôi"), no
    channel joined to an unknown capitalized name ("Facebook với MySpace"), and the
    channels it names (catalog names and aliases) are exactly the LLM's ``channels``.
    Any missing or extra channel is not accepted.
    """
    if not included or excluded:
        return False
    # Che "2 loại" (danh từ) nhưng giữ độ dài để vị trí các match kênh không lệch.
    question = _LOAI_NOUN.sub(lambda m: "_" * len(m[0]), question)
    if (
        _EXCLUSION_WORDS.search(question)
        or _UNCERTAIN_SCOPE.search(question.casefold())
        or _OR_WORDS.search(question)
    ):
        return False
    mentions = list(_CHANNEL_MENTION.finditer(question))
    if _compares_channels(question, mentions):
        return False
    if any(_negated(question, match) or _joined_to_unknown_name(question, match) for match in mentions):
        return False
    return {canonical_channel(match[0]) for match in mentions} == {canonical_channel(name) for name in included}


# Từ phủ định so trên câu GỐC, nhận đúng dạng có dấu hoặc dạng ASCII trơn ("ko tinh gg", "tru gg ra").
# Không so trên bản bỏ dấu: "toàn bộ" / "bộ phận" (bộ→bo) và "lưu trữ" (trữ→tru) sẽ thành phủ định giả.
_NEGATION_WORDS_ACCENTED = frozenset({"không", "chưa", "ngoài", "trừ", "bỏ", "loại"})
_NEGATION_WORDS_ASCII = frozenset(
    {"khong", "ko", "chua", "ngoai", "tru", "bo", "loai", "except", "excluding", "without"}
)
# Câu không dấu: "toan bo", "bo phan", "luu tru" không phải phủ định → che đi (giữ độ dài để vị trí không lệch).
# Tập đệm đóng: chỉ các từ này được đứng giữa từ phủ định và kênh ("bỏ phần của email", "ko tinh gg").
# Danh từ khác chen vào ("không tính thuế Google") → phủ định danh từ đó, không phải kênh.
_NEGATION_FILLER_WORDS = frozenset({
    "tính", "kể", "gồm", "phần", "của", "kênh", "nguồn", "bên", "team", "các", "cả",
    "tinh", "ke", "gom", "phan", "cua", "kenh", "nguon", "ben", "cac", "ca",
})
_ASCII_FALSE_NEGATION = re.compile(r"(?<!\w)(?:toan\s+bo|bo\s+phan|luu\s+tru)(?!\w)", re.IGNORECASE)
_FOLDED_NEGATION_AFTER = re.compile(r"\s*,?\s*(?:thi\s+thoi|khoi)(?!\w)", re.IGNORECASE)
# Kênh nối "và / với / ," ngay sau một kênh đã bị phủ định cũng bị phủ định: "bỏ email với tiktok".
_FOLDED_CHANNEL_JOIN = re.compile(r"\s*(?:,\s*(?:(?:va|voi|and)\s+)?|\s(?:va|voi|and)\s+)", re.IGNORECASE)
# "Google, Facebook thì giữ": kênh có "thì" theo sau mở vế mới, không còn nằm trong danh sách loại.
_FOLDED_TOPIC = re.compile(r"\s*,?\s*thi(?!\s+thoi)(?!\w)", re.IGNORECASE)
_FOLDED_OR = re.compile(r"(?<!\w)(?:hoac|or)(?!\w)", re.IGNORECASE)
# "loại trừ Facebook, kênh MySpace": "kênh" + tên ngoài catalog là một kênh chưa biết → không tin tập loại.
_FOLDED_CHANNEL_LABEL = re.compile(r"(?<!\w)kenh\s+(?=\w)", re.IGNORECASE)
# Trừ "kênh còn lại / khác / kia": nói về phần không bị loại ("Ngoài TikTok thì … các kênh còn lại"), không phải kênh lạ.
_FOLDED_OTHER_CHANNELS = re.compile(r"(?:con\s+lai|khac|kia)(?!\w)", re.IGNORECASE)
_FOLDED_COMPARISON = re.compile(
    r"(?<!\w)(?:so\s+sanh|so\s+voi|doi\s+chieu|chenh\s+lech|vs|versus|(?:tung|moi|theo)\s+kenh)(?!\w)",
    re.IGNORECASE,
)
_FOLDED_UNCERTAIN = re.compile(r"(?<!\w)(?:(?:khong|ko)\s+(?:phai\s+)?chi|(?:khong|ko)\s+(?:can\s+)?loai|not\s+only)(?!\w)", re.IGNORECASE)


_FOLDED_KEEP_TAIL = _keep_tail_regex(_strip_accents(tail) for tail in _KEEP_TAILS)


def _negated_original(text: str, folded: str, match: re.Match[str], start: int) -> bool:
    """Return whether a channel mention has a negation word just before or after it.

    Words are read from ``text`` (the NFC question with "toan bo" / "bo phan" / "luu tru"
    masked) and must be an accented negation ("bỏ", "trừ") or its plain ASCII form ("bo",
    "tru"), so "bộ phận Google" and "lưu trữ Google" are not negations. Between the
    negation and the channel only filler words may stand ("không tính phần của Google"),
    so "không tính thuế Google" negates the tax, not Google. Only words after ``start``
    (the end of the previous channel mention) count, so in "khong tinh Google, Facebook"
    the "khong" belongs to Google, not to Facebook. The "thì thôi / khỏi" tail is read on
    ``folded``.
    """
    if _FOLDED_NEGATION_AFTER.match(folded, match.end()):
        return True
    for word in reversed(text[start:match.start()].split()):
        word = word.strip(",.;:!?()\"'").casefold()
        if word in _NEGATION_WORDS_ACCENTED or word in _NEGATION_WORDS_ASCII:
            return True
        if word not in _NEGATION_FILLER_WORDS:
            return False
    return False


def _unverified_exclude_matches(question: str, included: set[str], excluded: list[str] | None) -> bool:
    """Return whether channels outside any channel clause still match an exclude-only LLM answer.

    For "T9/26 ko tinh gg", "tru gg ra" or "bỏ phần của email với tiktok ra" (no clause
    ``read_channel_scope`` can read), accept the LLM's ``exclude_channels`` only when it
    left ``channels`` empty and, mostly on the accent-stripped question: there is no hedge
    ("không chỉ"), no "hoặc", no channel comparison, no unknown name labelled "kênh"
    ("kênh MySpace"), no channel joined to an unknown capitalized name ("trừ Google với
    MySpace"), every channel mentioned is negated
    (a negation word, accented or plain ASCII as written in the question, before it and
    after the previous channel with only filler words such as "tính / phần / của" between, or
    "và / với / ," after a negated channel unless "thì" follows: "Facebook thì giữ"),
    no later channel followed by a keep tail ("Facebook vẫn tính / để nguyên", see
    ``_KEEP_TAILS``), and the channels mentioned (aliases included) are exactly ``exclude_channels``.

    Args:
        question: Raw Ticket question.
        included: Casefolded ``channels`` from the LLM.
        excluded: ``exclude_channels`` from the LLM.

    Returns:
        True when the exclude list is backed by the question, e.g. "tru gg ra" with
        ``["google"]``; False for "không tính Google, Facebook thì giữ" with
        ``["google", "facebook"]`` (Facebook is kept, not excluded).
    """
    if included or not excluded:
        return False
    question = normalize("NFC", question)
    folded = _strip_accents(question)
    masked = _ASCII_FALSE_NEGATION.sub(lambda hit: "_" * len(hit[0]), question)
    if (
        _FOLDED_UNCERTAIN.search(folded)
        or _FOLDED_OR.search(folded)
        or _FOLDED_COMPARISON.search(folded)
        or any(
            _CHANNEL_MENTION.match(folded, label.end()) is None
            and _FOLDED_OTHER_CHANNELS.match(folded, label.end()) is None
            for label in _FOLDED_CHANNEL_LABEL.finditer(folded)
        )
    ):
        return False
    # Vị trí trong `folded` trùng với câu gốc (bỏ dấu giữ 1 ký tự / 1 ký tự) → dùng lại được cho câu gốc.
    mentions = list(_CHANNEL_MENTION.finditer(folded))
    if not mentions or any(_joined_to_unknown_name(question, match) for match in mentions):
        return False
    previous: re.Match[str] | None = None
    for match in mentions:
        # "không tính Google, Facebook vẫn tính / để nguyên": kênh nối sau có đuôi giữ lại → không phải loại.
        if previous is not None and _FOLDED_KEEP_TAIL.match(folded, match.end()):
            return False
        chained = (
            previous is not None
            and _FOLDED_CHANNEL_JOIN.fullmatch(folded, previous.end(), match.start()) is not None
            and not _FOLDED_TOPIC.match(folded, match.end())
        )
        if not (chained or _negated_original(masked, folded, match, previous.end() if previous else 0)):
            return False
        previous = match
    return {canonical_channel(match[0]) for match in mentions} == {canonical_channel(name) for name in excluded}


# "tru" không dấu ngay trước kênh ("tru gg ra", "tru fb ra"): "trừ" (loại) hay không, LLM hay đọc ngược thành
# channels=[X] → không tin fallback nào, hỏi lại (kèm proposal). Che trước từ ghép không dấu chứa "tru"
# ("du tru / luu tru / tich tru / cu tru / tru so") để không kích hoạt nhầm. "trừ" có dấu không bị ảnh hưởng.
_ASCII_TRU_COMPOUND = re.compile(r"(?<!\w)(?:(?:du|luu|tich|cu)\s+tru|tru\s+so)(?!\w)", re.IGNORECASE)
# Tập đệm đóng, tối đa 2 từ giữa "tru" và kênh ("tru kenh gg", "tru phan cua fb", "tru di gg"). Không dùng \w+
# tự do: "tru chi phi quang cao Google" là "tru" đứng xa, không phải loại Google. _NEGATION_FILLER_WORDS thiếu "đi".
_TRU_FILLER_WORDS = ("kenh", "phan", "cua", "di", "cac", "ben", "nguon", "kênh", "phần", "của", "đi", "các", "bên", "nguồn")
_ASCII_TRU = re.compile(rf"(?<!\w)tru\s+(?:(?:{'|'.join(_TRU_FILLER_WORDS)})\s+){{0,2}}", re.IGNORECASE)


def _ascii_tru_before_channel(question: str) -> bool:
    """Return whether a plain ASCII "tru" stands right before a channel name ("tru gg ra").

    "tru" is read on the NFC question (so "trừ" with diacritics never matches) after
    masking compounds such as "du tru" / "luu tru"; up to two filler words from
    ``_TRU_FILLER_WORDS`` may stand between ("tru phan cua fb ra"). The channel is read
    on the accent-stripped question, aliases included ("gg", "fb").

    Args:
        question: Raw Ticket question.

    Returns:
        True for "Chi phí tháng 10/2026 tru gg ra" or "tru kenh gg ra"; False for
        "du tru chi phi Google", "tru chi phi quang cao Google" and "trừ Google ra".
    """
    question = normalize("NFC", question)
    folded = _strip_accents(question)
    masked = _ASCII_TRU_COMPOUND.sub(lambda hit: "_" * len(hit[0]), question)
    return any(_CHANNEL_MENTION.match(folded, hit.end()) for hit in _ASCII_TRU.finditer(masked))


def _validate_channel_scope(question: str, channels: list[str] | None, excluded: list[str] | None) -> bool:
    """Check both polarities against explicit, bounded channel clauses.

    When no clause can be read, a one-polarity answer whose channels are exactly the
    channels the question names is still accepted as ready (see ``_unverified_include_matches``
    and ``_unverified_exclude_matches``), as on develop. Those fallbacks refuse a negated
    mention ("đừng lấy email" → ``channels=["email"]``), so such a reversed reading is
    rejected here and ``_validate_analysis`` asks back with a proposal. Polarity is
    otherwise unchecked — a reversed reading the fallbacks miss is a known limitation.
    A plain ASCII "tru" right before a channel ("tru gg ra") is never accepted, whichever
    list the LLM filled (see ``_ascii_tru_before_channel``).
    """
    if _ascii_tru_before_channel(question):
        logger.info("channel_scope_ascii_tru")
        return False
    included_keys = {name.casefold() for name in channels or []}
    scope = read_channel_scope(question, frozenset(included_keys))
    if scope is not None:
        return scope == (included_keys, set(excluded or []))
    if _unverified_include_matches(question, included_keys, excluded):
        logger.info("channel_scope_unverified_include channels=%s", ",".join(sorted(included_keys)))
        return True
    if _unverified_exclude_matches(question, included_keys, excluded):
        logger.info("channel_scope_unverified_exclude channels=%s", ",".join(sorted(excluded or [])))
        return True
    return False


# Chỉ còn là fallback: câu không nhắc kênh catalog nào và LLM cũng không đọc ra kênh → không dựng được chip mang giá trị.
_CHANNEL_SCOPE_SUGGESTION = "Xác nhận danh sách kênh cần lấy và danh sách kênh cần loại trừ."
# Chip kênh mang giá trị (#127). Bộ sinh (_channel_scope_chip) và bộ đọc (_read_channel_chip) dùng chung các hằng
# này + CHANNEL_DISPLAY để chip nào sinh ra cũng đọc lại được khi Manager bấm (câu gửi lên = câu gốc + "\n" + chip).
_CHIP_INCLUDE = "Chỉ lấy"
_CHIP_EXCLUDE = "Không tính"
_CHIP_ALL = "Tất cả kênh"
_CHIP_MAX = 4
_CHIP_DISPLAY_TO_CODE = MappingProxyType({display.casefold(): code for code, display in CHANNEL_DISPLAY.items()})
_CHIP_LINE = re.compile(rf"(?P<verb>{_CHIP_INCLUDE}|{_CHIP_EXCLUDE})\s+(?P<names>.+)", re.IGNORECASE)
_CHIP_NAME_SEPARATOR = re.compile(
    rf"\s*{re.escape(_CHIP_JOIN.strip())}\s*|\s+{re.escape(_CHIP_JOIN_LAST.strip())}\s+",
    re.IGNORECASE,
)


def _chip_channel_codes(names: Iterable[str] | None) -> set[str]:
    """Return the catalog channels among ``names`` (aliases mapped, unknown names dropped)."""
    return {catalog_channel(name).strip().casefold() for name in names or []} & set(CHANNEL_DISPLAY)


def _join_channel_names(codes: set[str]) -> str:
    """Join catalog channels as display names in catalog order ("Google và TikTok", "Google, TikTok và Email")."""
    names = [display for code, display in CHANNEL_DISPLAY.items() if code in codes]
    if len(names) == 1:
        return names[0]
    return f"{_CHIP_JOIN.join(names[:-1])}{_CHIP_JOIN_LAST}{names[-1]}"


def _channel_scope_chip(include: set[str], exclude: set[str]) -> str:
    """Return the chip text for a channel scope of catalog codes; include wins when both are set.

    Example: ``({"google"}, set())`` → "Chỉ lấy Google"; ``(set(), set())`` → "Tất cả kênh".
    """
    if include:
        return f"{_CHIP_INCLUDE} {_join_channel_names(include)}"
    if exclude:
        return f"{_CHIP_EXCLUDE} {_join_channel_names(exclude)}"
    return _CHIP_ALL


def _channel_scope_chips(question: str, channels: list[str] | None, excluded: list[str] | None) -> list[str]:
    """Build value-carrying channel chips for a channel-scope ask-back (#127).

    Order: the LLM's reading (when it named a catalog channel), then "Chỉ lấy" / "Không tính"
    over every catalog channel the question names (aliases included), then "Tất cả kênh";
    duplicates removed, at most ``_CHIP_MAX``. The list is the same with or without a
    proposal: the UI shows chips only when there is no proposal (docs/api_contract.md),
    so whenever the proposal is dropped (verifier, builder, last clarification turn)
    every chip, the LLM's reading included, is still there.

    Args:
        question: Ticket question, clarification lines included.
        channels: Include channels read by the LLM, possibly aliases ("gg").
        excluded: Exclude channels read by the LLM.

    Returns:
        Chip texts, e.g. ``["Không tính TikTok và Email", "Chỉ lấy TikTok và Email", "Tất cả kênh"]``
        for an LLM reading of "không tính Email và TikTok"; ``[_CHANNEL_SCOPE_SUGGESTION]``
        when neither the question nor the LLM names a catalog channel.
    """
    llm_include, llm_exclude = _chip_channel_codes(channels), _chip_channel_codes(excluded)
    mentioned = _mentioned_channels(question) & set(CHANNEL_DISPLAY)
    chips = []
    if llm_include or llm_exclude:
        chips.append(_channel_scope_chip(llm_include, llm_exclude))
    if mentioned:
        chips += [_channel_scope_chip(mentioned, set()), _channel_scope_chip(set(), mentioned)]
    if not chips:
        return [_CHANNEL_SCOPE_SUGGESTION]
    chips.append(_CHIP_ALL)
    return list(dict.fromkeys(chips))[:_CHIP_MAX]


def _read_channel_chip(question: str) -> tuple[set[str], set[str]] | None:
    """Read the newest channel chip the Manager clicked among the clarification lines.

    The first line is the original question and is never read as a chip. The other lines
    are read from the bottom up: the newest chip line wins over earlier ones, and lines
    that are not chips (a period answer such as "tháng 10/2026", "Xác nhận: …") are
    skipped, so a chip still applies after a later ask-back about something else.
    Only a whole line in chip form counts (see ``_parse_channel_chip``).

    Args:
        question: Ticket question joined with its clarification lines by "\\n".

    Returns:
        ``(include, exclude)`` catalog codes of the newest chip, e.g. ``(set(), {"google"})``
        for "Chi phí tru gg ra\\nKhông tính Google\\ntháng 10/2026"; None when no
        clarification line is a chip.
    """
    _, *clarifications = normalize("NFC", question).split("\n")
    for line in reversed(clarifications):
        if (scope := _parse_channel_chip(line)) is not None:
            return scope
    return None


def _parse_channel_chip(line: str) -> tuple[set[str], set[str]] | None:
    """Parse one line in chip form ("Chỉ lấy Google và TikTok", "Không tính Email", "Tất cả kênh").

    Every name must be a catalog display name listed once; anything else ("hoặc", "Zalo")
    is not a chip. A trailing "." and surrounding spaces are ignored.

    Returns:
        ``(include, exclude)`` catalog codes, ``(set(), set())`` for "Tất cả kênh", or None.
    """
    line = line.strip().rstrip(".").strip()
    if line.casefold() == _CHIP_ALL.casefold():
        return set(), set()
    match = _CHIP_LINE.fullmatch(line)
    if match is None:
        return None
    codes: list[str] = []
    for name in _CHIP_NAME_SEPARATOR.split(match["names"]):
        code = _CHIP_DISPLAY_TO_CODE.get(name.strip().casefold())
        if code is None or code in codes:
            return None
        codes.append(code)
    scope = set(codes)
    return (scope, set()) if match["verb"].casefold() == _CHIP_INCLUDE.casefold() else (set(), scope)


# "tru gg ra", "tru gg, fb ra": sau kênh đầu, các kênh nối bằng "," / "và" / "với" (đọc trên câu bỏ dấu), rồi "ra".
_FOLDED_TRU_CHANNEL_JOIN = re.compile(r"\s*,\s*(?:(?:va|voi)\s+)?|\s+(?:va|voi)\s+", re.IGNORECASE)
_TRU_TAIL = re.compile(r"\s+ra(?!\w)", re.IGNORECASE)


def _ascii_tru_clauses(text: str) -> list[tuple[int, int, list[str]]]:
    """Find every plain ASCII "tru <channel list> [ra]" clause: ``(start, end, catalog channels)``.

    Detection matches ``_ascii_tru_before_channel`` (compounds such as "du tru" are masked,
    "trừ" with diacritics never matches); positions are shared between the NFC text and its
    accent-stripped copy, which keeps one character per character.
    """
    folded = _strip_accents(text)
    masked = _ASCII_TRU_COMPOUND.sub(lambda hit: "_" * len(hit[0]), text)
    clauses = []
    for hit in _ASCII_TRU.finditer(masked):
        channel = _CHANNEL_MENTION.match(folded, hit.end())
        if channel is None:
            continue
        names, end = [canonical_channel(channel[0])], channel.end()
        while (join := _FOLDED_TRU_CHANNEL_JOIN.match(folded, end)) and (
            following := _CHANNEL_MENTION.match(folded, join.end())
        ):
            names.append(canonical_channel(following[0]))
            end = following.end()
        if tail := _TRU_TAIL.match(text, end):
            end = tail.end()
        clauses.append((hit.start(), end, names))
    return clauses


def _rewrite_ascii_tru_clauses(text: str, clause: Callable[[list[str]], str]) -> str:
    text = normalize("NFC", text)
    for start, end, names in reversed(_ascii_tru_clauses(text)):
        text = f"{text[:start]} {clause(names)} {text[end:]}"
    return re.sub(r"\s+([,.;?!])", r"\1", re.sub(r"\s{2,}", " ", text)).strip()


def _drop_ascii_tru_clause(text: str) -> str:
    """Remove every plain ASCII "tru <channel list> [ra]" clause ("tru gg ra", "tru Google, Facebook ra")."""
    return _rewrite_ascii_tru_clauses(text, lambda _names: "")


def _ascii_tru_as_exclusion(text: str) -> str:
    """Spell every plain ASCII "tru <channels>" as "không tính <channels>" ("tru Email" → "không tính Email").

    "tru" before a channel can only mean "trừ" (exclude), but the LLM reads it as "chỉ lấy" or as the
    UC03 subtraction (J32, AR12 N82). Only the LLM text changes; ``_validate_channel_scope`` still asks
    back on the original question, now with an exclude-only proposal.
    """
    return _rewrite_ascii_tru_clauses(text, lambda names: _chip_clause((set(), set(names))) or "")


def _chip_clause(scope: tuple[set[str], set[str]]) -> str | None:
    """Return a chip as an inline clause ("không tính Google", "chỉ lấy Google và TikTok"); None for all channels."""
    chip = _channel_scope_chip(*scope)
    return None if chip == _CHIP_ALL else chip[0].lower() + chip[1:]


def _llm_question(question: str) -> str:
    """Rewrite a question whose clarification lines hold a channel chip into one line for the LLM (#127).

    Probes with the real LLM: a chip on its own line ("…\\nKhông tính Google"), any other
    clarification line after it ("…\\ntháng 10/2026"), or a plain "tru gg ra" all made it
    answer ``unsupported``, while the same content as one sentence came back ready. So, only
    when some clarification line is a chip: drop "tru <channel> ra" from the original
    question (the chip already states the scope), then join every clarification line with
    ", " — the newest chip as a clause ("không tính Google"; "Tất cả kênh" adds none; older
    chips are dropped, as in ``_read_channel_chip``), other lines verbatim. Without a chip
    the question is returned unchanged, except that a plain "tru <channel>" is spelled
    "không tính <channel>" (``_ascii_tru_as_exclusion``). Only the text sent to the LLM changes: the ticket,
    its clarifications and every code check keep the original question.

    Args:
        question: Normalized question joined with its clarification lines by "\\n".

    Returns:
        The LLM text, e.g. "Chi phí quảng cáo tháng 10/2026, không tính Google, tháng 10/2026"
        for "Chi phí quảng cáo tháng 10/2026 tru Google ra\\nKhông tính Google\\ntháng 10/2026".
    """
    first, *clarifications = question.split("\n")
    chips = [_parse_channel_chip(line) for line in clarifications]
    newest = max((index for index, chip in enumerate(chips) if chip is not None), default=None)
    if newest is None:
        return _ascii_tru_as_exclusion(question) if _ascii_tru_before_channel(first) else question
    parts = [_drop_ascii_tru_clause(first).rstrip(" ,.;?!")]
    for index, (line, chip) in enumerate(zip(clarifications, chips, strict=True)):
        if chip is None:
            parts.append(line.strip())
        elif index == newest:
            parts.append(_chip_clause(chip) or "")
    return ", ".join(part for part in parts if part)
