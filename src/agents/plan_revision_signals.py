"""Plan revision: read period / channel / threshold / ranking signals from analyst feedback (split from plan_revision.py, which re-exports it)."""

import re
from datetime import timedelta
from decimal import Decimal
from typing import Literal

from pydantic import ValidationError

from src.agents.capability_parameters import (
    BARE_OPERATORS,
    INCLUSIVE_OF,
    OPERATORS,
    RANK_LIMIT,
    RankingParameters,
    ThresholdParameters,
    extract_threshold,
    inclusive_operator_hint,
    normalize_money,
    scaled_value,
    unit_fits,
)
from src.agents.capability_registry import CAPABILITY_REGISTRY
from src.agents.plan_revision_models import (
    _EDIT_CLAUSE_SPLIT,
    _THRESHOLD_VALUE,
    _RankingChange,
    _RevisionChanges,
    _ThresholdChange,
)
from src.agents.planner import (
    PERIOD_ROLE,
    PERIOD_TOKEN,
    TARGET_LABELS,
    PlannerAnalysis,
    PlannerTicket,
    channel_names_pattern,
    explicit_low_ratio,
    explicit_period_roles,
    read_channel_scope,
    resolve_trend_range,
    ticket_periods,
)
from src.agents.query_registry import (
    CHANNEL_ALIASES,
    EXCLUSION_CHANNELS,
    METRIC_REGISTRY,
    canonical_channel,
    normalize_channels,
)

# Từ khóa hành động trên kênh, tìm (search) trong mệnh đề chứa tên kênh. Thứ tự quan trọng:
# cụm cụ thể được xét trước rồi che đi, để "chỉ loại" không bị đếm thành "chỉ" + "loại"
# và "không loại … nữa" (gỡ khỏi danh sách loại) không bị đếm thành "loại".
_CHANNEL_EDITS = {
    "clear": r"(?:bỏ|xóa|xoá)\s+(?:toàn\s+bộ|tất\s+cả)\s+(?:điều\s+kiện|bộ\s+lọc)\s+loại\s+trừ(?:\s+kênh)?",
    "replace": r"chỉ\s+loại(?:\s+trừ)?|(?:đổi|thay)\s+danh\s+sách\s+loại\s+trừ\s+(?:thành|sang|bằng)",
    "remove": r"(?:không|đừng|thôi|bỏ|gỡ|hủy|huỷ)\s+loại(?:\s+trừ)?|gỡ(?:\s+kênh)?",
    "add": (
        r"loại(?:\s+trừ)?|bỏ(?:\s+qua)?|ngoại\s+trừ|trừ"
        # "không tính", "không cần xét", văn nói không dấu "ko tinh"
        r"|(?:không|khong|ko|k)\s+(?:cần\s+|can\s+)?(?:tính|tinh|xét|xet)"
    ),
    "include": r"chỉ(?!\s+số)|riêng|giới\s+hạn\s+(?:ở|trong|vào)|đổi\s+kênh\s+sang|thay\s+kênh\s+bằng|only",
}
# Tín hiệu trong góp ý cho ranking / threshold: kết quả cuối phải khớp tín hiệu, kể cả phần LLM không trả.
_ASC_WORDS = re.compile(r"\b(?:ít|thấp|nhỏ)(?:\s+\w+){0,2}?\s+nhất\b|\btăng\s+dần\b")
_DESC_WORDS = re.compile(r"\b(?:nhiều|cao|lớn)(?:\s+\w+){0,2}?\s+nhất\b|\bgiảm\s+dần\b")
# "ít nhất 10" / "tối đa 10" là số lượng, không phải hướng sắp xếp.
_QUANTITY_BOUND = re.compile(r"\b(?:ít nhất|tối thiểu|nhiều nhất|tối đa)\s*\d")
# Từ vựng toán tử của extract_threshold (bỏ "bằng" / "=" vì hay là từ nối, bỏ "hơn" / "vượt" đứng trơ),
# thêm ký hiệu ≥ ≤ (dạng "… hoặc bằng" đã có sẵn trong OPERATORS).
_OPERATOR_OF = {
    word: operator for word, operator in OPERATORS.items() if operator != "eq" and word not in BARE_OPERATORS
} | {"≥": "gte", "≤": "lte"}
# Cụm dài khớp trước; chỉ tính khi ngay sau là một số ("trên Facebook", "từ tháng 9" không phải toán tử).
_OPERATOR_WORDS = re.compile(
    r"(?<!\w)(" + "|".join(re.escape(word) for word in sorted(_OPERATOR_OF, key=len, reverse=True)) + r")\s*(?=-?\d)"
)
# Nhãn vai trò kỳ ngay trước token kỳ, cho cả "kỳ gốc sang 2026-08" (planner chỉ nhận "là / : / =").
_ROLE_BEFORE = re.compile(
    rf"\b{PERIOD_ROLE}\s*(?:(?:là|:|=|sang|thành|về|bằng)\s*)?(?:(?:toàn\s+bộ|cả)\s+)?(?:từ\s+)?$", re.IGNORECASE
)
_RATIO_WORDS = re.compile(r"t[ỷỉ]\s+lệ|ngưỡng|low[_ ]ratio|tiêu\s+chí\s+thấp|%", re.IGNORECASE)
# Tên ngay sau từ khóa phạm vi kênh, cho guard kênh ngoài catalog ("Chỉ lấy Zalo").
_CHANNEL_NAME_AFTER_SCOPE = re.compile(
    r"(?<!\w)(?:chỉ(?:\s+(?:lấy|tính|dùng))?|riêng|loại(?:\s+(?:trừ|thêm))?|không\s+tính|ngoại\s+trừ|bỏ(?:\s+qua)?)"
    r"\s+(?P<label>kênh\s+)?(?P<name>[^\s,.;:!?]+)",
    re.IGNORECASE,
)
_METRIC_EDIT_PREFIX = (
    r"(?:(?:chỉ\s+)?(?:đổi|sửa|thay|dùng|đặt|chọn)\s+)?(?:metric|chỉ\s+số)(?:\s+|\s*[:=]\s*)(?:(?:sang|thành|bằng)\s+)?"
)
_NOT_CHANNEL_WORDS = frozenset({"top", "bottom", "roas", "metric"})
_CHANNEL_EDIT_PATTERNS = {action: re.compile(rf"(?<!\w)(?:{pattern})(?!\w)") for action, pattern in _CHANNEL_EDITS.items()}
_TRAILING_THOI = re.compile(r"(?<!\w)thôi(?!\w)")
_KEEP_CLAUSE = re.compile(r"\s*giữ\b", re.IGNORECASE)
# "đổi từ X sang / thành Y": phần sau chữ nối cuối là giá trị mới.
_NEW_VALUE_SPLIT = re.compile(r"(?<!\w)(?:sang|thành)(?!\w)", re.IGNORECASE)


def _channel_in_feedback(name: str, feedback: str) -> bool:
    """Return whether ``feedback`` names this channel, directly or by an alias of the same channel."""
    canonical = canonical_channel(name)
    spellings = {name.casefold(), canonical} | {alias for alias, target in CHANNEL_ALIASES.items() if target == canonical}
    folded = " ".join(feedback.casefold().split())
    return any(re.search(rf"(?<!\w){re.escape(spelling)}(?!\w)", folded) for spelling in spellings)


def _llm_channel_names(changes: _RevisionChanges) -> list[str]:
    exclusion = changes.exclude_channels
    return [*(changes.channels or []), *((exclusion and exclusion.channels) or [])]


def _channel_actions(clause: str) -> set[str]:
    """Return the channel actions whose keywords appear in ``clause`` (casefolded)."""
    actions = set()
    for action, keyword in _CHANNEL_EDIT_PATTERNS.items():
        if keyword.search(clause):
            actions.add(action)
            clause = keyword.sub(" ", clause)
    # "TikTok thôi" = chỉ lấy TikTok; "Loại TikTok thôi" chỉ là 1 hành động loại.
    if not actions and _TRAILING_THOI.search(clause):
        actions.add("include")
    return actions


def _channel_edits_match(clauses: list[str], changes: _RevisionChanges) -> bool:
    """Check each channel edit against the action keywords around that channel in the feedback ``clauses``.

    Every mention of a catalog channel, or of a channel the LLM returned, is looked up in
    its clause: a clause with one action keyword must match the LLM action for that
    channel; a clause with conflicting keywords asks back; a clause with no keyword is a
    plain reference ("giữ nguyên kênh Facebook") and must not be edited.

    Returns:
        False (caller asks back) when an LLM edit is not backed by a matching keyword,
        a mentioned channel is edited by a different action, or the actions conflict.
    """
    exclusion = changes.exclude_channels
    expected: dict[str, set[str]] = {}
    if changes.channels is not None:
        expected["include"] = {canonical_channel(name) for name in normalize_channels(changes.channels) or []}
    if exclusion is not None:
        expected[exclusion.action] = {canonical_channel(name) for name in normalize_channels(exclusion.channels) or []}
    if "clear" in expected and not any("clear" in _channel_actions(clause) for clause in clauses):
        return False
    names = re.compile(channel_names_pattern(
        set(EXCLUSION_CHANNELS) | set(CHANNEL_ALIASES) | {name.casefold() for name in _llm_channel_names(changes)}
    ))
    seen: dict[str, set[str]] = {action: set() for action in expected}
    for clause in clauses:
        mentioned = {canonical_channel(name) for name in names.findall(clause)}
        if not mentioned:
            continue
        actions = _channel_actions(clause) - {"clear"}
        if len(actions) > 1:
            return False
        for name in mentioned:
            edited = {action for action, channels in expected.items() if name in channels}
            if not actions:
                if edited:
                    return False
                continue
            action = next(iter(actions))
            if edited != {action}:
                return False
            seen[action].add(name)
    return all(seen[action] == channels for action, channels in expected.items() if action != "clear")


def _metric_edit_matches(clauses: list[str], changes: _RevisionChanges) -> bool:
    """Return whether a metric edit is stated as its own clause ("đổi metric sang ad_spend")."""
    return changes.metric is None or any(
        re.fullmatch(_METRIC_EDIT_PREFIX + re.escape(changes.metric.casefold()), clause) for clause in clauses
    )


def _drop_kept_clauses(feedback: str) -> str:
    """Return ``feedback`` without clauses that keep a value ("giữ kỳ …"), joined by " ; "."""
    return " ; ".join(clause for clause in _EDIT_CLAUSE_SPLIT.split(feedback) if not _KEEP_CLAUSE.match(clause))


def _after_last_connector(text: str) -> str:
    """Return the part of ``text`` after the last "sang" / "thành" (the whole text if none)."""
    return _NEW_VALUE_SPLIT.split(text)[-1]


def _feedback_period(
    feedback: str, value: str, *, comparing: bool, trend: bool, role: str = "target"
) -> tuple | None:
    """Return the period an LLM ``value`` refers to, read from ``feedback`` itself.

    The LLM string is never trusted as the period ("2026-11-01" would be a single day).
    Clauses that keep a value ("giữ kỳ …") and tokens without a year ("thay vì tháng 10")
    are ignored. One complete period in the feedback → that period; several → only the
    one equal to the normalized ``value``. For a comparison, an explicit role label
    ("kỳ gốc", "kỳ chính") must agree.

    Returns:
        ``(start, end)``, or None when the period is missing or ambiguous.
    """
    text = _drop_kept_clauses(feedback)
    try:
        windows, _, _, _ = ticket_periods(PlannerTicket(question=text), comparing)
    except (ValueError, OverflowError):
        return None
    if comparing:
        return _labelled_period(text, role)
    # "đổi từ X sang / thành Y": kỳ sau chữ nối cuối là kỳ mới, kỳ trước đó là kỳ cũ.
    after = _after_last_connector(text)
    if trend:
        # Trend đọc khoảng như lúc tạo ticket ("tháng 7/2026 đến tháng 9/2026" = 1 khoảng 3 tháng).
        source = after if PERIOD_TOKEN.search(after) else text
        try:
            return resolve_trend_range(PlannerTicket(question=source))
        except (ValueError, OverflowError):
            return None
    if len(windows) == 1:
        return windows[0]
    if len(windows) >= 2 and after != text:
        try:
            later, _, _, _ = ticket_periods(PlannerTicket(question=after), False)
        except (ValueError, OverflowError):
            later = []
        if len(later) == 1:
            return later[0]
    try:
        normalized, partial, _, _ = ticket_periods(PlannerTicket(question=value), False)
    except (ValueError, OverflowError):
        return None
    if len(normalized) != 1 or partial or normalized[0] not in windows:
        return None
    return normalized[0]


def _labelled_period(text: str, role: str) -> tuple | None:
    """Return the one complete period labelled with ``role`` ("target" / "base") in ``text``.

    For a comparison the field the LLM filled must match the role label in the feedback
    ("kỳ gốc / đối chiếu" ↔ compare_period). Tokens without a year are skipped.

    Returns:
        ``(start, end)``, or None when that role has no labelled period, several, or the
        same period also carries the other role.
    """
    labelled: dict[str, set] = {"target": set(), "base": set()}
    for match in PERIOD_TOKEN.finditer(text):
        before = _ROLE_BEFORE.search(text[: match.start()])
        roles = set(explicit_period_roles(text, match))
        if before:
            roles.add("target" if " ".join(before["role"].casefold().split()) in TARGET_LABELS else "base")
        try:
            windows, partial, _, _ = ticket_periods(PlannerTicket(question=match[0]), False)
        except (ValueError, OverflowError):
            return None
        if len(windows) != 1 or partial:
            continue
        for found in roles:
            labelled[found].add(windows[0])
    mine = labelled[role]
    other = labelled["base" if role == "target" else "target"]
    if len(mine) != 1 or mine & other:
        return None
    return next(iter(mine))


def _ratio_number(number: str, *, percent: bool) -> Decimal:
    """Parse "0,65" / "65" (with ``percent``) into a Decimal ratio; range checks stay with the caller."""
    value = Decimal(number.replace(",", "."))
    return value / 100 if percent else value


def _feedback_low_ratio(feedback: str, value: str) -> float | None:
    """Parse the LLM ``low_ratio`` and keep it only when ``feedback`` states that number.

    Accepts the value as a decimal or a percentage on either side ("0.65" ↔ "65%").

    Returns:
        The ratio in (0, 1], or None when it cannot be parsed or is not in the feedback.
    """
    try:
        ratio = explicit_low_ratio(value)
    except ValueError:
        return None
    if ratio is None:
        match = re.fullmatch(r"\s*(\d+(?:[.,]\d+)?)\s*(%)?\s*", value)
        if match is None:
            return None
        ratio = float(_ratio_number(match[1], percent=bool(match[2])))
    if not 0 < ratio <= 1:
        return None
    if not _RATIO_WORDS.search(feedback):
        return None
    stated = set()
    # Bỏ token kỳ trước: "1" trong "tháng 1/2026" không phải ngưỡng.
    for number, percent in re.findall(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s*(%)?", PERIOD_TOKEN.sub(" ", feedback)):
        stated.add(_ratio_number(number, percent=bool(percent)))
    return ratio if Decimal(str(ratio)) in stated else None


def _threshold_value(text: str, unit: Literal["VND", "ratio"]) -> Decimal | None:
    """Parse a threshold value copied from feedback, e.g. "450tr" or "1.8".

    Spoken amounts ("450tr", "1 tỷ 2") are rewritten by ``normalize_money`` first.

    Returns:
        The value in VND or as a ratio, or None when the text is not exactly one number
        whose unit fits ``unit`` (a money unit for VND; none or "lần" for ratio).
    """
    text = normalize_money(text)
    match = _THRESHOLD_VALUE.fullmatch(text)
    if match is None:
        return None
    word = match["unit"]
    if not unit_fits(word, ratio=unit == "ratio"):
        return None
    return scaled_value(match["number"], word)


def _signal_text(feedback: str) -> str:
    """Return the normalized part of ``feedback`` that states the new value.

    In "đổi từ X sang / thành Y" only Y is the request, so signals are read after the
    last "sang" / "thành".
    """
    return _after_last_connector(normalize_money(feedback))


def _operator_signals(feedback: str, current: str | None = None) -> set[str]:
    """Return the threshold operators stated in ``feedback`` (after the last "sang / thành").

    "bằng … cũng lấy" / "kể cả bằng" turns strict operators inclusive (lt → lte, gt → gte),
    so an LLM strict operator then disagrees and the caller asks back. When that phrase is
    the only signal ("bằng 3 cũng phải xuất hiện"), it makes the ``current`` operator inclusive.
    """
    text = _signal_text(feedback)
    found = {_OPERATOR_OF[word] for word in _OPERATOR_WORDS.findall(text)}
    if inclusive_operator_hint(text):
        if not found and current is not None:
            found = {current}
        found = {INCLUSIVE_OF.get(operator, operator) for operator in found}
    return found


def _direction_signals(feedback: str) -> set[str]:
    """Return the sort directions stated in ``feedback`` ("asc" / "desc"), ignoring quantity bounds."""
    text = _QUANTITY_BOUND.sub(" ", _signal_text(feedback))
    return {direction for direction, words in (("asc", _ASC_WORDS), ("desc", _DESC_WORDS)) if words.search(text)}


def _pick(llm: str | None, signals: set[str], current: str) -> str | None:
    """Resolve one field from the LLM value, the feedback signals and the baseline.

    Several signals, or an LLM value the feedback does not state → None (ask back). No
    LLM value → the single signal if any (a signal beats a stale baseline), else ``current``.
    """
    if len(signals) > 1 or (llm is not None and signals != {llm}):
        return None
    return llm if llm is not None else next(iter(signals), current)


def _agrees(signals: set[str], value: str) -> bool:
    """Return whether the feedback signals allow ``value``: at most one signal, and it is ``value``."""
    return signals <= {value}


def _revised_ranking(change: _RankingChange, feedback: str, current: RankingParameters) -> RankingParameters | None:
    """Merge an LLM ranking edit into ``current``; None when it is not grounded in ``feedback``."""
    limit = current.limit
    if change.limit is not None:
        if not re.fullmatch(r"\d{1,3}", change.limit.strip()):
            return None
        limit = int(change.limit)
    direction = _pick(change.direction, _direction_signals(feedback), current.direction)
    if direction is None:
        return None
    try:
        return RankingParameters(limit=limit, direction=direction)
    except ValidationError:
        return None


def _revised_threshold(
    change: _ThresholdChange, feedback: str, current: ThresholdParameters
) -> ThresholdParameters | None:
    """Merge an LLM threshold edit into ``current``; None when it is not grounded or cannot be parsed."""
    operator = _pick(change.operator, _operator_signals(feedback, current.operator), current.operator)
    if operator is None:
        return None
    value = current.value
    if change.value is not None:
        value = _threshold_value(change.value, current.unit)
        if value is None:
            return None
    return ThresholdParameters(operator=operator, value=value, unit=current.unit)


def _unknown_channel(feedback: str, known: set[str]) -> bool:
    """Return whether ``feedback`` scopes a channel that code cannot check ("Chỉ lấy Zalo").

    A name right after an include / exclude keyword counts as a channel when it is
    labelled "kênh" or capitalised. Names in the catalog, in ``known`` (channels the LLM
    returned or the plan already has, casefolded) and metric words are not unknown.
    """
    for match in _CHANNEL_NAME_AFTER_SCOPE.finditer(feedback):
        name = match["name"].strip(",.;:!?")
        if not name or not (match["label"] or name[0].isupper()):
            continue
        folded = name.casefold()
        if canonical_channel(folded) in EXCLUSION_CHANNELS or folded in _NOT_CHANNEL_WORDS or folded in METRIC_REGISTRY:
            continue
        if not any(folded == channel or channel.startswith(folded + " ") for channel in known):
            return True
    return False


def _feedback_signals_agree(feedback: str, baseline: PlannerAnalysis, final: PlannerAnalysis) -> bool:
    """Check that every signal stated in ``feedback`` is reflected in ``final``.

    Guards the LLM path against omissions: a field the LLM left out keeps its baseline
    value, so each signal is read by code and compared with the final analysis, whatever
    the LLM returned. Clauses that keep a value ("giữ …") are ignored. Like periods,
    value / operator / limit / direction / low_ratio are read only after the last
    "sang / thành" (``_signal_text``), so an old value stated before it does not count;
    numbers are read after removing period tokens.

    Returns:
        False (caller asks back) when a stated period, low_ratio, limit, direction,
        operator / value, metric code or channel scope differs from ``final``, a
        changed limit / value has no number in the feedback, or a channel named in the
        feedback (alias included) is in neither the final channels nor exclusions.
    """
    capability = CAPABILITY_REGISTRY[baseline.intent]
    filters = final.filters
    kept = _drop_kept_clauses(feedback)
    numbers_text = PERIOD_TOKEN.sub(" ", kept)
    # "Đổi ngưỡng từ 250 triệu thành 450tr": chỉ phần sau "thành" là giá trị mới.
    normalized = _signal_text(numbers_text)
    # Kỳ: kỳ đầy đủ trong góp ý phải là kỳ cuối.
    try:
        windows, _, _, _ = ticket_periods(PlannerTicket(question=kept), False) if kept.strip() else ([], [], None, {})
    except (ValueError, OverflowError):
        return False
    final_window = (filters.period_start, filters.period_end)
    if capability.periods == 2:
        for role, window in (("target", final_window), ("base", (filters.compare_start, filters.compare_end))):
            labelled = _labelled_period(kept, role)
            if labelled is not None and labelled != window:
                return False
        if any(window not in (final_window, (filters.compare_start, filters.compare_end)) for window in windows):
            return False
    elif windows:
        # Đưa kỳ cuối vào như "giá trị LLM": cùng luật chọn kỳ với đường LLM (1 kỳ / sau "sang" / khớp giá trị).
        label = f"{filters.period_start.isoformat()} đến {(filters.period_end - timedelta(days=1)).isoformat()}"
        expected = _feedback_period(feedback, label, comparing=False, trend=capability.max_periods is not None)
        if expected != final_window:
            return False
    # low_ratio (UC03).
    if capability.allows_low_ratio:
        try:
            ratio = explicit_low_ratio(normalized)
        except ValueError:
            return False
        if ratio is not None and Decimal(str(ratio)) != Decimal(str(filters.low_ratio)):
            return False
    numbers = {match["number"].replace(",", ".") for match in _THRESHOLD_VALUE.finditer(normalized)}
    # Ranking: top N / N chiến dịch và từ hướng.
    if final.ranking is not None:
        limits = RANK_LIMIT.findall(normalized)
        if len(limits) > 1 or (limits and int(limits[0]) != final.ranking.limit):
            return False
        if final.ranking.limit != baseline.ranking.limit and str(final.ranking.limit) not in numbers:
            return False
        if not _agrees(_direction_signals(numbers_text), final.ranking.direction):
            return False
    # Threshold: từ toán tử và giá trị.
    if final.threshold is not None:
        if not _agrees(_operator_signals(numbers_text, baseline.threshold.operator), final.threshold.operator):
            return False
        stated = extract_threshold(normalized, final.metrics[0])
        if stated is not None and stated.value != final.threshold.value:
            return False
        if final.threshold.value != baseline.threshold.value:
            candidates = {
                _threshold_value(match[0], final.threshold.unit)
                for match in _THRESHOLD_VALUE.finditer(normalized)
            }
            if final.threshold.value not in candidates:
                return False
    # Metric: mã metric nêu trong góp ý phải nằm trong metric cuối.
    folded = kept.casefold()
    mentioned = {metric for metric in METRIC_REGISTRY if re.search(rf"(?<!\w){metric}(?!\w)", folded)}
    if not mentioned <= set(final.metrics):
        return False
    # Kênh: phạm vi kênh đọc được bằng code phải khớp channels / exclude_channels cuối.
    raw_names = {channel.casefold() for channel in [*(filters.channels or []), *(filters.exclude_channels or [])]}
    final_channels = {canonical_channel(channel) for channel in filters.channels or []}
    final_excluded = {canonical_channel(channel) for channel in filters.exclude_channels or []}
    scope = read_channel_scope(kept, frozenset(raw_names | set(CHANNEL_ALIASES)))
    if scope is not None:
        include, exclude = ({canonical_channel(name) for name in names} for names in scope)
        if (include and include != final_channels) or not exclude <= final_excluded:
            return False
    # Mọi kênh (kể cả alias) nhắc trong góp ý phải có trong channels / exclude_channels cuối. Chặn ca
    # "top 4 ben Email": không có từ khóa phạm vi nên read_channel_scope bỏ qua, LLM bỏ luôn Email vẫn lọt.
    # Bỏ qua mệnh đề gỡ / xóa loại trừ (kênh biến mất là đúng) và phần trước "sang / thành" (giá trị cũ).
    named = re.compile(rf"(?<!\w){channel_names_pattern(set(EXCLUSION_CHANNELS) | set(CHANNEL_ALIASES))}")
    for clause in _EDIT_CLAUSE_SPLIT.split(kept.casefold()):
        if _channel_actions(clause) & {"remove", "clear"}:
            continue
        if any(
            canonical_channel(name) not in final_channels | final_excluded
            for name in named.findall(_after_last_connector(clause))
        ):
            return False
    return True
