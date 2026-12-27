"""Planner: planner validation (split from planner.py, which re-exports it)."""

import json
import logging
import re
from datetime import date

from src.agents.agentic_rag.planner_context import RetrievalScope
from src.agents.ask_back_buttons import spending_without_period
from src.agents.capability_parameters import (
    SHORTEST_SERIES,
    extract_ranking,
    extract_threshold,
    trend_windows,
)
from src.agents.capability_registry import CAPABILITY_REGISTRY, ROAS_METRICS
from src.agents.channel_split import (
    asks_which_channel,
    channel_ranking,
    channel_split_issue,
    per_channel,
    splits_by_channel,
)
from src.agents.planner_channels import (
    _ascii_tru_before_channel,
    _channel_scope_chips,
    _mentioned_channels,
    _negated,
    _read_channel_chip,
    _unverified_include_matches,
    _validate_channel_scope,
    channel_filter_issue,
    missing_channel_issue,
    read_channel_scope,
    sales_channel_filter_issue,
)
from src.agents.planner_guards.roas_gap_threshold import (
    _has_roas_gap_evidence,
    _named_roas_metrics,
    roas_filter_chip_threshold,
)
from src.agents.planner_metrics import (
    _fill_metric_domains,
    _literal_metric_label,
    _metric_chips,
    _metric_clarification,
    _metric_label_matches,
    _metric_text,
    _metric_vocabulary,
    _MetricVocabulary,
    _outside_single_metric,
    _query_metric_issue,
    _rank_without_metric,
    _unqualified_metric_terms,
    names_both_roas,
    picks_campaigns,
)
from src.agents.planner_models import AnalysisFilters, PlannerAnalysis, PlannerTicket
from src.agents.planner_patterns import (
    _AMBIGUOUS_TT,
    _AMBIGUOUS_TT_SUGGESTION,
    _CHANNEL_MENTION,
    _CHANNEL_SCOPE,
    _METRIC_CLARIFICATION,
    _PUBLIC_AMBIGUOUS_METRIC_TERMS,
    _ROAS_GAP_LABEL,
    PERIOD_TOKEN,
    channel_names_pattern,
)
from src.agents.planner_periods import (
    _cumulative_wording,
    _non_contiguous_periods,
    _partial_grain_period,
    _period_chips,
    _unsupported_period_coverage_issue,
    asks_in_weeks,
    explicit_low_ratio,
    latest_periods,
    period_coverage_issue,
    range_intent,
    resolve_periods,
    resolve_trend_range,
    ticket_periods,
    trend_range_hint,
)
from src.agents.query_registry import (
    EXCLUSION_CHANNELS,
    METRIC_REGISTRY,
    Domain,
    PlannerIntent,
    canonical_channel,
    catalog_channel,
    normalize_channels,
)
from src.models.schemas import PlannerStatus
from src.services.tracing import GUARDRAIL, traced

logger = logging.getLogger("ai20k.planner")
_PERIOD_CLARIFICATION = re.compile(
    r"\b(?:kỳ(?:\s+chính)?|tháng(?:\s+và\s+năm)?|năm|khoảng\s+thời\s+gian)\b", re.IGNORECASE
)
_OTHER_CLARIFICATION = re.compile(
    r"\b(?:ngưỡng|kênh|chiến\s+dịch|campaign|metric|chỉ\s+số|roas|đối\s+chiếu|so\s+sánh|grain|mâu\s+thuẫn)\b",
    re.IGNORECASE,
)
# Chip bấm = câu làm rõ gửi lại Planner → viết đúng ngôn ngữ prompt, không chữ "so sánh" (LLM chọn compare_period),
# không nhắc kỳ khác (LLM hỏi lại kỳ đối chiếu), không "chỉ" / "đối chiếu" (guard kênh đọc thành mệnh đề kênh /
# so sánh kênh). Chip 1 dẫn tới query_metric một ROAS, chip 2 là câu UC03 chuẩn.
_ROAS_GAP_CHOICES = (
    "Một con số ROAS báo cáo tổng cho đúng kỳ đã hỏi",
    "Campaign nào có ROAS báo cáo cao nhưng ROAS đối soát thấp",
)


_RANKING_CLARIFICATION = "Ghi rõ số chiến dịch từ 1 đến 100 và xếp theo giá trị cao nhất hay thấp nhất."
_CAMPAIGN_SCOPE = re.compile(r"\b(?:theo(?: từng)?|từng|mỗi|per|by)\s+(?:campaigns?|camps?|chiến dịch)\b")


def _explicit_roas_gap(ticket: PlannerTicket) -> PlannerAnalysis | None:
    """Recover a classifier abstention only for an entirely recognized UC03 request."""
    question = ticket.question.casefold().strip(" ,.;?!")
    scope = _CHANNEL_SCOPE.search(question)
    intent_text = question[:scope.start()] if scope else question
    periods = list(PERIOD_TOKEN.finditer(intent_text))
    if len(periods) != 1:
        return None
    period = periods[0]
    # A recognized label and one period must account for the entire prefix.
    before = intent_text[:period.start()].strip(" ,;")
    after = intent_text[period.end():].strip(" ,;")
    if (before and after) or not _ROAS_GAP_LABEL.fullmatch(before or after):
        return None
    try:
        target, _ = resolve_periods(ticket, comparing=False)
    except (ValueError, OverflowError):
        return None
    if target is None:
        return None

    filters = AnalysisFilters()
    if scope:
        name = channel_names_pattern(set(EXCLUSION_CHANNELS))
        remainder = question[scope.end():]
        if not re.fullmatch(rf"{name}(?:\s*(?:,\s*(?:(?:và|and)\s+)?|(?:và|and)\s+){name})*", remainder):
            return None
        names = normalize_channels(re.findall(rf"(?<!\w){name}", remainder))
        if scope["include"]:
            filters.channels = names
        else:
            filters.exclude_channels = names
    return PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=PlannerIntent.ROAS_GAP,
        domains=[Domain.MARKETING, Domain.SALES],
        metrics=["reported_roas", "reconciled_roas"],
        filters=filters,
    )


_NON_CONTIGUOUS_SUM_SUGGESTION = (
    "Cộng dồn chỉ tính trên các tháng liền nhau — bạn muốn tổng cả khoảng (gồm tháng ở giữa) "
    "hay so sánh từng tháng?"
)


@traced("planner.missing_slot_clarification", inputs=lambda result, ticket, question, *_: question)
def _missing_slot_clarification(
    result: PlannerAnalysis,
    ticket: PlannerTicket,
    question: str,
    vocabulary: _MetricVocabulary,
    knowledge_scope: RetrievalScope | None,
) -> PlannerAnalysis | None:
    """Replace the LLM's prompt-style chips with value chips when one query_metric slot is missing (#133).

    Code reads the question and its clarification lines itself; the LLM's suggestions are not parsed.
    Slots are asked one at a time, metric first, then period:

    1. No metric label read: ``Dùng <display_name>.`` for every metric of the caller's
       Knowledge scope (RBAC) that query_metric accepts, in ``METRIC_REGISTRY`` order, at most
       ``_MAX_METRIC_CHIPS``. A family word ("doanh thu") narrows the chips to its family.
    2. Exactly one metric, in scope, and no main period: month chips from the coverage of the
       metric's domains (see ``_period_chips``).
    3. Exactly one metric, in scope, and a main period: both slots are known, so the LLM's
       ask-back gets a ready proposal (see ``_slot_proposal``).

    Args:
        result: The LLM's needs_clarification analysis.
        ticket: Ticket whose question holds the original line plus clarification lines.
        question: ``ticket.question`` folded by ``_metric_text``.
        vocabulary: Metric vocabulary of the caller's Knowledge scope.
        knowledge_scope: Caller's Knowledge scope, for re-validating a proposal.

    Returns:
        A needs_clarification analysis with value chips or with a proposal, or None to keep
        the LLM's own clarification (several metrics, a period error, comparison period,
        threshold and other cases).
    """
    matches, _ = _metric_label_matches(question, vocabulary)
    if not matches and spending_without_period(ticket, result.metrics, question):
        matches = {"ad_spend"}
    if not matches:
        accepts = CAPABILITY_REGISTRY[PlannerIntent.QUERY_METRIC].accepts_metrics
        terms = {
            term for term in set(vocabulary.ambiguous).union(_PUBLIC_AMBIGUOUS_METRIC_TERMS)
            if re.search(_literal_metric_label(term), question)
        }
        if terms:
            family = _metric_clarification(terms, vocabulary, PlannerIntent.QUERY_METRIC)
            return family if family.suggestions != [_METRIC_CLARIFICATION] else None
        chips = _metric_chips([name for name in METRIC_REGISTRY if accepts([name])], vocabulary)
        return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips) if chips else None
    if len(matches) != 1:
        return None
    metric = next(iter(matches))
    if metric not in vocabulary.display_names:
        return None  # ngoài Knowledge scope của người hỏi: không gợi ý kỳ, để luồng cũ chặn
    try:
        target, _ = resolve_periods(ticket, comparing=False)
    except (ValueError, OverflowError):
        return None
    if target is not None:
        return _slot_proposal(result, ticket, metric, target, knowledge_scope)
    chips = _period_chips(ticket, METRIC_REGISTRY[metric].domains)
    return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips) if chips else None


# Từ của intent khác query_metric mà _OUTSIDE_METRIC_SCOPE chưa bắt (nó cần số / "so sánh" / "xếp hạng"…).
_NOT_SINGLE_VALUE = re.compile(
    r"\b(?:so với|tháng trước|kỳ trước|cùng kỳ|ngưỡng|vượt|chênh|biến động|thay đổi|"
    r"top|bottom|xếp|rank|compare|vs|threshold|trend)\b"
)


def _slot_proposal(
    result: PlannerAnalysis,
    ticket: PlannerTicket,
    metric: str,
    target: tuple[date, date],
    knowledge_scope: RetrievalScope | None,
) -> PlannerAnalysis | None:
    """Attach a ready reading built from the slots code read when the LLM still asks back.

    Measured with the real LLM: after the Manager clicks a period chip ("Chi phí quảng cáo là
    bao nhiêu?" then "Tháng 11/2026"), the classifier keeps asking for the period although both
    slots are on the lines. The candidate is a single-metric query_metric over ``target`` (month
    grain, every channel); it goes through ``_validate_analysis`` like an LLM reading, then the
    #124 flow (verifier, plan builder, Proposal, [Đúng]). No extra LLM call is made here.

    Args:
        result: The LLM's needs_clarification analysis, kept as the ask-back.
        ticket: Ticket whose question holds the original line plus clarification lines.
        metric: The one in-scope metric code read from the question.
        target: Main period resolved by ``resolve_periods``, end exclusive.
        knowledge_scope: Caller's Knowledge scope.

    Returns:
        ``result`` carrying the candidate as proposal, or None (old behaviour) when the
        question names a channel or a comparison / threshold / ranking word, or the
        candidate is not a ready single-metric query_metric.
    """
    folded = _metric_text(ticket.question)
    if _mentioned_channels(ticket.question) or _NOT_SINGLE_VALUE.search(folded):
        return None
    candidate = PlannerAnalysis(
        status=PlannerStatus.READY,
        intent=PlannerIntent.QUERY_METRIC,
        domains=sorted(Domain(name) for name in METRIC_REGISTRY[metric].domains),
        metrics=[metric],
        filters=AnalysisFilters(grain="month", period_start=target[0], period_end=target[1]),
    )
    try:
        candidate = _validate_analysis(candidate, ticket, knowledge_scope=knowledge_scope)
    except ValueError:
        return None
    if (
        candidate.status != PlannerStatus.READY
        or candidate.intent != PlannerIntent.QUERY_METRIC
        or candidate.metrics != [metric]
    ):
        return None
    logger.info("planner_slot_proposal metric=%s", metric)
    return result.with_proposal(candidate)


_ERROR_CODE = re.compile(r"[a-z_]+")


def safe_error_detail(exc: Exception) -> str:
    """Return a log-safe detail for an exception: its internal error code, or else its class name.

    Internal codes ("query_metric_invalid_metrics") are logged as is. Any other message
    (spaces, capitals, punctuation; e.g. a pydantic ``ValidationError``, which is a
    ``ValueError``) may quote user input, so only the class name is returned.

    Args:
        exc: The caught exception.

    Returns:
        ``"invalid_plan_metrics"`` for ``PlanBuildError("invalid_plan_metrics")``;
        ``"ValueError"`` for ``ValueError("Bad Input: Chi phí email")``.
    """
    message = str(exc)
    return message if _ERROR_CODE.fullmatch(message) else type(exc).__name__


def _channel_scope_candidate(
    result: PlannerAnalysis, ticket: PlannerTicket, knowledge_scope: RetrievalScope | None,
) -> PlannerAnalysis | None:
    """Re-validate trusting the LLM's channel scope; keep only a ready single-metric query_metric.

    Every other check (unmentioned_channel, channel_filter_issue, capability, period…) still
    runs. A check that raises means no proposal, never a Planner retry.

    A question that names a channel ("spend gg", "Google ấy") but a candidate with neither
    ``channels`` nor ``exclude_channels`` is dropped: the proposal sentence would have no
    channel clause, so the Manager could not see the channel was lost.

    A candidate is also dropped when its ``channels`` (include) may be reversed: the question
    has a plain ASCII "tru" before a channel ("tru gg ra", see ``_ascii_tru_before_channel``),
    or names an included channel negated ("đừng lấy email", see ``_negated``). A wrong-way
    proposal is worse than asking back; an exclude-only candidate ("tru gg" → exclude
    google) keeps its proposal.
    """
    try:
        candidate = _validate_analysis(result, ticket, knowledge_scope=knowledge_scope, trust_channel_scope=True)
    except ValueError as exc:
        # pydantic ValidationError cũng là ValueError, message có thể chứa input người dùng → safe_error_detail.
        logger.info("planner_proposal_dropped reason=invalid_candidate detail=%s", safe_error_detail(exc))
        return None
    if (
        candidate.status != PlannerStatus.READY
        or candidate.intent != PlannerIntent.QUERY_METRIC
        or len(candidate.metrics) != 1
    ):
        return None
    filters = candidate.filters or AnalysisFilters()
    if _mentioned_channels(ticket.question) and not (filters.channels or filters.exclude_channels):
        logger.info("planner_proposal_dropped reason=channel_missing")
        return None
    # Proposal ngược chiều ("tru gg ra", "đừng lấy email" mà ứng viên lại CHỈ LẤY kênh đó) nguy hiểm hơn hỏi lại.
    # Ứng viên loại trừ ("tru gg" → exclude google) là đúng chiều → giữ.
    included = set(filters.channels or [])
    if (included and _ascii_tru_before_channel(ticket.question)) or any(
        canonical_channel(match[0]) in included and _negated(ticket.question, match)
        for match in _CHANNEL_MENTION.finditer(ticket.question)
    ):
        logger.info("planner_proposal_dropped reason=channel_polarity")
        return None
    return candidate


@traced("planner.validate_analysis", kind=GUARDRAIL, inputs=lambda result, ticket, **kw: result)
def _validate_analysis(
    result: PlannerAnalysis,
    ticket: PlannerTicket,
    *,
    knowledge_scope: RetrievalScope | None = None,
    trust_channel_scope: bool = False,
) -> PlannerAnalysis:
    llm_result = result  # bản gốc của LLM, để chạy lại khi dựng ứng viên đề xuất
    # Kênh chưa có dữ liệu: đọc từ câu gốc, không phụ thuộc output LLM (kể cả output lỗi) → kiểm đầu tiên.
    # Không map về kênh gần nhất, không hỏi lại — báo thẳng là chưa có.
    if issue := missing_channel_issue(ticket.question):
        return issue
    # LLM hỏi lại câu Sales-only + lọc kênh: chip nào cũng dẫn tới cùng lời từ chối của builder → báo luôn (AR12).
    # LLM READY giữ luồng cũ (builder từ chối) trừ khi guard bên dưới sắp hỏi lại.
    if (
        result.status == PlannerStatus.NEEDS_CLARIFICATION
        and _read_channel_chip(ticket.question) is None
        and (sales_issue := sales_channel_filter_issue(ticket.question))
    ):
        return sales_issue
    domains = set(result.domains)
    if len(result.domains) != len(domains):
        raise ValueError("duplicate_domains")

    if len(result.metrics) != len(set(result.metrics)):
        raise ValueError("duplicate_metrics")
    for name in result.metrics:
        metric = METRIC_REGISTRY.get(name)
        if metric is None:
            raise ValueError("unknown_metric")
        if not metric.domains.issubset(domains):
            raise ValueError("missing_metric_domains")

    if result.status == PlannerStatus.UNSUPPORTED:
        if (
            result.intent is not None or result.domains or result.metrics or result.filters is not None
            or result.metric_scope or result.ranking or result.threshold or result.trend_periods
        ):
            raise ValueError("unsupported_has_analysis")
        # LLM từ chối câu chỉ có metric + kỳ ngoài coverage + phạm vi kênh → hỏi lại kỳ như contract (AR12 N90).
        if coverage_issue := _unsupported_period_coverage_issue(ticket, _metric_vocabulary(knowledge_scope)):
            return coverage_issue
    if result.status == PlannerStatus.NEEDS_CLARIFICATION:
        if not any(suggestion.strip() for suggestion in result.suggestions):
            raise ValueError("clarification_requires_suggestions")
    elif result.suggestions:
        raise ValueError("unexpected_suggestions")

    if result.status != PlannerStatus.READY and (
        rank_issue := _rank_without_metric(ticket.question, _metric_vocabulary(knowledge_scope))
    ):
        return rank_issue

    if result.status != PlannerStatus.READY:
        explicit_gap = _explicit_roas_gap(ticket)
        if explicit_gap is not None:
            result = explicit_gap

    if result.status != PlannerStatus.UNSUPPORTED and _AMBIGUOUS_TT.search(ticket.question):
        others = result.suggestions if result.status == PlannerStatus.NEEDS_CLARIFICATION else []
        return PlannerAnalysis(
            status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=[_AMBIGUOUS_TT_SUGGESTION, *others],
        )

    if (
        result.status == PlannerStatus.READY and len(result.metrics) == 1
        and result.intent in {PlannerIntent.QUERY_METRIC, PlannerIntent.COMPARE_PERIOD, PlannerIntent.TREND_ANALYSIS}
        and (meant := range_intent(ticket)) and meant != result.intent
    ):
        # "Gộp tháng 8 và tháng 9… tổng": một giá trị cộng dồn. "chi phí từ t8 đến t11": từng tháng + tổng.
        # Cùng một câu, LLM lúc chọn so sánh (chỉ lấy tháng sau), lúc trend, lúc tổng; kỳ do code đọc lại ở dưới.
        logger.info("planner_range intent=%s->%s", result.intent.value, meant.value)
        previous = result.filters or AnalysisFilters()
        result = result.model_copy(update={
            "intent": meant,
            "metric_scope": None,
            "filters": previous.model_copy(update={"compare_start": None, "compare_end": None}),
            "trend_periods": None,
        })
    elif (
        result.status == PlannerStatus.READY
        and result.intent in {PlannerIntent.COMPARE_PERIOD, PlannerIntent.TREND_ANALYSIS}
        and _cumulative_wording(ticket.question)
        and _non_contiguous_periods(ticket)
    ):
        # "tổng tháng 8 và tháng 10 cộng lại": muốn tổng nhưng tháng rời. Không cộng lén tháng 9,
        # cũng không trả bảng so sánh T10 vs T8 thay cho tổng → hỏi lại.
        logger.info("planner_cumulative_non_contiguous intent=%s", result.intent.value)
        return PlannerAnalysis(
            status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=[_NON_CONTIGUOUS_SUM_SUGGESTION],
        )
    elif (
        result.status == PlannerStatus.READY
        and result.intent == PlannerIntent.ROAS_GAP
        and not _has_roas_gap_evidence(ticket.question)
        and len(named := _named_roas_metrics(ticket.question)) == 1
    ):
        # K16 / J32 (kể cả sau chip 1): câu nêu đúng MỘT nhãn ROAS mà LLM vẫn chọn UC03 → hỏi đúng một ROAS.
        # Giữ kỳ / kênh LLM đã điền (thường đúng), bỏ phần riêng của UC03; các guard dưới kiểm lại như ready thường.
        metric = named[0]
        logger.info("planner_roas_gap_to_query_metric metric=%s", metric)
        previous = result.filters or AnalysisFilters()
        result = result.model_copy(update={
            "intent": PlannerIntent.QUERY_METRIC,
            "metrics": [metric],
            "domains": sorted(METRIC_REGISTRY[metric].domains),
            "filters": previous.model_copy(update={"compare_start": None, "compare_end": None, "low_ratio": None}),
        })

    if result.status == PlannerStatus.READY and result.intent == PlannerIntent.QUERY_METRIC and result.metrics and picks_campaigns(ticket.question):
        # "liệt kê campaign ROAS trên 4", "chiến dịch nào … nhất" mà LLM chọn 1 số tổng: trả lời sai câu hỏi mà không ai thấy.
        # Câu có đúng 1 ngưỡng / 1 chiều xếp thì code đọc được → lọc / xếp hạng; không thì hỏi lại. Nhắc cả 2 loại ROAS
        # ("báo cáo đẹp hơn thực tế nhiều nhất") là hỏi độ chênh: xếp theo 1 loại vẫn sai ý.
        both = _has_roas_gap_evidence(ticket.question) or names_both_roas(ticket.question)
        intent = None if both else PlannerIntent.FILTER_METRIC if extract_threshold(ticket.question, result.metrics[0]) else (
            PlannerIntent.RANK_METRIC if extract_ranking(ticket.question) else None)
        logger.info("planner_total_for_picked_campaigns metric=%s intent=%s", result.metrics[0], intent)
        if intent is None:
            choices = _ROAS_GAP_CHOICES if both else [_RANKING_CLARIFICATION]
            return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=list(choices))
        result = result.model_copy(update={"intent": intent, "metric_scope": None})

    filters = result.filters or AnalysisFilters()
    folded_question = ticket.question.casefold()
    # Câu đã qua normalize_question ("kênh gg" → "kênh Google") mà LLM vẫn chép alias "gg": alias không còn
    # trong câu → đổi về tên catalog để khớp câu. Alias còn nguyên văn trong câu (PLANNER_NORMALIZE=0) giữ như cũ.
    channels = normalize_channels([
        channel if re.search(rf"(?<!\w){re.escape(channel.strip().casefold())}(?!\w)", folded_question)
        else catalog_channel(channel)
        for channel in filters.channels or []
    ])
    # "tru gg": LLM chép "gg" từ câu → đổi về tên catalog ngay, vì exclude_channels chỉ nhận mã kênh catalog.
    excluded = normalize_channels([catalog_channel(channel) for channel in filters.exclude_channels or []])
    if channels is None and excluded is None:
        # The LLM may drop an explicit channel clause ("không tính TikTok"); recover it
        # only when the question states it unambiguously, otherwise the scope check asks.
        if scope := read_channel_scope(ticket.question):
            channels = normalize_channels(sorted(scope[0]))
            excluded = normalize_channels(sorted(scope[1]))
        elif len(named := _mentioned_channels(ticket.question)) == 1 and _unverified_include_matches(ticket.question, named, None):
            # "ROAS báo cáo Google": LLM lúc điền channels, lúc để trống (AR12 N09 N27). Câu nêu đúng 1 kênh, không phủ
            # định / so sánh kênh: LLM điền kênh đó thì code vẫn nhận → để trống cũng đọc y như vậy, khỏi hỏi lại.
            logger.info("channel_scope_filled channel=%s", *named)
            channels = sorted(named)
    # Manager đã bấm chip kênh (#127), kể cả ở lượt làm rõ trước: chip mới nhất là phạm vi đã chốt → thay cách hiểu
    # của LLM, bỏ qua guard kênh
    # (kể cả "tru gg ra" / "không chỉ…" trong câu gốc, vốn làm guard luôn hỏi lại).
    chip_scope = _read_channel_chip(ticket.question)
    if chip_scope is not None:
        logger.info(
            "channel_scope_chip include=%s exclude=%s", ",".join(sorted(chip_scope[0])), ",".join(sorted(chip_scope[1]))
        )
        channels = normalize_channels(sorted(chip_scope[0]))
        excluded = normalize_channels(sorted(chip_scope[1]))
    # Kênh loại đã đổi về tên catalog ở trên → nhận cả khi câu chỉ nhắc alias ("tru gg" → "google").
    mentioned = _mentioned_channels(ticket.question)
    for channel in [*(channels or []), *(excluded or [])]:
        if re.search(rf"(?<!\w){re.escape(channel.casefold())}(?!\w)", ticket.question.casefold()):
            continue
        if channel not in (excluded or []) or canonical_channel(channel) not in mentioned:
            raise ValueError("unmentioned_channel")
    channel_issue = channel_filter_issue(channels, excluded)
    if channel_issue:
        return channel_issue
    capability = CAPABILITY_REGISTRY.get(result.intent)
    if filters.low_ratio is not None and (capability is None or not capability.allows_low_ratio):
        raise ValueError("low_ratio_requires_uc03")
    comparing = capability is not None and capability.periods == 2
    if not comparing and (filters.compare_start is not None or filters.compare_end is not None):
        raise ValueError("comparison_dates_require_compare_period")

    recover_period = (
        result.status == PlannerStatus.NEEDS_CLARIFICATION
        and result.intent == PlannerIntent.ROAS_GAP
        and set(result.metrics) == ROAS_METRICS
        and all(
            _PERIOD_CLARIFICATION.search(suggestion) and not _OTHER_CLARIFICATION.search(suggestion)
            for suggestion in result.suggestions
            if suggestion.strip()
        )
    )
    if result.status != PlannerStatus.READY and not recover_period:
        if result.intent in {None, PlannerIntent.QUERY_METRIC}:
            question = _metric_text(ticket.question)
            if not _outside_single_metric(question):
                vocabulary = _metric_vocabulary(knowledge_scope)
                if terms := _unqualified_metric_terms(question, vocabulary):
                    return _metric_clarification(terms, vocabulary, PlannerIntent.QUERY_METRIC)
                if result.status == PlannerStatus.NEEDS_CLARIFICATION and (
                    slot := _missing_slot_clarification(result, ticket, question, vocabulary, knowledge_scope)
                ):
                    return slot
        return result
    if not trust_channel_scope and chip_scope is None:
        if not _validate_channel_scope(ticket.question, channels, excluded):
            if sales_issue := sales_channel_filter_issue(ticket.question, result.metrics, filtered=True):
                return sales_issue
            return PlannerAnalysis(
                status=PlannerStatus.NEEDS_CLARIFICATION,
                suggestions=_channel_scope_chips(ticket.question, channels, excluded),
            ).with_proposal(_channel_scope_candidate(llm_result, ticket, knowledge_scope))
    # Giống exclude_channels: "chỉ lấy gg" phải lọc "google" (tên catalog), không lọc chuỗi "gg".
    # Đổi sau các check trên vì chúng đối chiếu tên kênh với câu hỏi gốc.
    channels = normalize_channels([catalog_channel(channel) for channel in channels or []])
    if channel_issue := channel_filter_issue(channels, excluded):
        return channel_issue
    if result.intent is None or not result.metrics:
        raise ValueError("ready_requires_intent_and_metrics")

    if capability is None or not capability.accepts_metrics(result.metrics):
        raise ValueError(f"{result.intent}_invalid_metrics")
    if result.intent == PlannerIntent.ROAS_GAP and not _has_roas_gap_evidence(ticket.question):
        # "ROAS" trơn (không nhãn báo cáo / đối soát) mà LLM chọn UC03: không đoán là ROAS nào → hỏi lại.
        # Câu nêu đúng một nhãn ROAS đã được chuyển sang query_metric ở trên.
        logger.info("planner_roas_gap_without_evidence")
        return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=list(_ROAS_GAP_CHOICES))
    scope = None
    ranking = threshold = None
    series = asked_range = None
    if capability.metric_scopes:
        if issue := _query_metric_issue(ticket, result, _metric_vocabulary(knowledge_scope)):
            return issue
        scope = "campaign" if _CAMPAIGN_SCOPE.search(ticket.question.casefold()) else "total"
        if scope == "total" and (splits_by_channel(ticket.question) or asks_which_channel(ticket.question)):
            if issue := channel_split_issue(ticket.question, result.metrics):
                return issue
            scope = "channel"
    elif result.metric_scope is not None:
        raise ValueError("metric_scope_requires_query_metric")
    elif capability.accepts_scope("channel") and per_channel(ticket.question):
        if issue := channel_split_issue(ticket.question, result.metrics):
            return issue
        scope = "channel"

    grain = "week" if asks_in_weeks(ticket.question) else ticket.grain or filters.grain or "month"
    suggestions = []
    # Chip "Lọc ROAS đối soát < X" đã chốt chỉ số: câu gốc nhắc cả 2 ROAS nhưng không hỏi lại "ROAS nào".
    roas_filter_chip = (
        result.intent == PlannerIntent.FILTER_METRIC and result.metrics == ["reconciled_roas"]
        and roas_filter_chip_threshold(ticket.question, "reconciled_roas") is not None
    )
    if result.intent in {PlannerIntent.RANK_METRIC, PlannerIntent.FILTER_METRIC, PlannerIntent.TREND_ANALYSIS} and not roas_filter_chip:
        if issue := _query_metric_issue(ticket, result, _metric_vocabulary(knowledge_scope), single_value=False):
            return issue
    if result.intent == PlannerIntent.RANK_METRIC:
        ranking = channel_ranking(ticket.question) if scope == "channel" else extract_ranking(ticket.question)
        # Theo kênh: LLM đọc câu "chiến dịch nào … nhất" nên trả top 1; số kênh do code quyết, chỉ chiều xếp phải khớp.
        agrees = result.ranking is None or (result.ranking.direction == ranking.direction if scope and ranking else result.ranking == ranking)
        if ranking is None or not agrees:
            suggestions.append(_RANKING_CLARIFICATION)
    if result.intent == PlannerIntent.FILTER_METRIC:
        threshold = extract_threshold(ticket.question, result.metrics[0])
        if roas_filter_chip:
            threshold = roas_filter_chip_threshold(ticket.question, "reconciled_roas")
        if threshold is None or (result.threshold is not None and result.threshold != threshold):
            suggestions.append("Ghi một toán tử, giá trị ngưỡng và đơn vị phù hợp với chỉ số.")
    low_ratio = None
    if capability.allows_low_ratio:
        try:
            low_ratio = explicit_low_ratio(ticket.question)
        except ValueError:
            suggestions.append("Xác nhận một ngưỡng ROAS lớn hơn 0 và không vượt quá 100%.")
    try:
        if capability.max_periods is not None:
            target, base = resolve_trend_range(ticket), None
        else:
            target, base = resolve_periods(ticket, comparing)
        if target is not None and capability.max_periods is not None:
            if latest := latest_periods(target, grain, capability.max_periods):
                # Dài hơn trần: trả phần gần nhất + nói rõ phần bị cắt, thay vì bắt hỏi lại (Khuê 2026-12-21).
                series, asked_range = latest
                target = series[0][0], series[-1][1]
            else:
                series = trend_windows(*target, grain, minimum=SHORTEST_SERIES if range_intent(ticket) else capability.periods, maximum=capability.max_periods)
            if not series or (asked_range is None and result.trend_periods is not None and result.trend_periods != series):
                suggestions.append(trend_range_hint(target, grain))
    except (ValueError, OverflowError) as exc:
        target = base = None
        if str(exc) == "conflicting_period_hint":
            suggestions.append("Xác nhận kỳ cần dùng vì kỳ trong câu hỏi và kỳ gợi ý không khớp.")
        else:
            suggestions.append("Xác nhận lại các mốc thời gian và năm cần phân tích.")
    else:
        if target is None:
            # Thiếu mỗi tháng / năm → chip tháng bấm được; kỳ khác ("quý 3", "đầu năm 2026") vẫn hỏi bằng lời.
            named = ticket_periods(ticket, comparing)[1]
            by_month = grain == "month" and capability.periods == 1 and all(kind == "tháng" for kind, _ in named)
            chips = _period_chips(ticket, result.domains) if by_month else []
            suggestions.extend(chips or ["Cung cấp kỳ chính, kèm năm."])
        if comparing and base is None:
            suggestions.append("Cung cấp kỳ đối chiếu, kèm năm.")
    # Giới hạn #12: kỳ đã chốt mà có tháng ngoài dữ liệu seed → hỏi lại trước Gate 1, không dựng plan ra bảng rỗng.
    # Chạy cả trong _channel_scope_candidate → ứng viên ngoài coverage không READY → không có proposal.
    if coverage_issue := period_coverage_issue(result.domains, (target, base)):
        return coverage_issue
    # Trend đã tự kiểm kỳ trọn grain trong trend_windows; các intent khác: SQL bind đúng ngày nhưng báo cáo
    # gắn nhãn cả kỳ, nên khoảng ngày lẻ hoặc "nửa đầu tháng" (đã resolve thành cả tháng) phải hỏi lại.
    if capability.max_periods is None and _partial_grain_period(ticket, grain, target, base):
        unit = "tuần" if grain == "week" else "tháng"
        suggestions.append(f"App đang tính theo {unit} — bạn muốn xem cả {unit} chứa khoảng ngày này không?")

    if suggestions and (
        sales_issue := sales_channel_filter_issue(ticket.question, result.metrics, filtered=bool(channels or excluded))
    ):
        return sales_issue
    period_start, period_end = target or (None, None)
    compare_start, compare_end = base or (None, None)
    resolved_filters = AnalysisFilters(
        grain=grain,
        period_start=period_start,
        period_end=period_end,
        compare_start=compare_start,
        compare_end=compare_end,
        channels=channels,
        exclude_channels=excluded,
        low_ratio=low_ratio,
    )
    return result.model_copy(
        update={
            "status": PlannerStatus.NEEDS_CLARIFICATION if suggestions else PlannerStatus.READY,
            "filters": resolved_filters,
            "suggestions": suggestions,
            "metric_scope": scope,
            "ranking": ranking,
            "threshold": threshold,
            "trend_periods": series or None,
        }
    ).with_asked_range(asked_range)


_FILTER_FIELDS = ("channels", "exclude_channels")


def _relocate_misplaced_fields(content: str) -> str:
    """Move fields the LLM put at the wrong level before strict schema parsing.

    The model often understands the request but places channel filters next to
    ``threshold`` instead of inside ``filters``, adds ``metric_scope`` to a
    non-query intent, or lists only part of a metric's domains (``["sales"]`` for
    ``reconciled_roas``), or repeats the intent name as ``status``. These are rejected by the strict schema / validation
    (``extra_forbidden`` / ``metric_scope_requires_query_metric`` /
    ``missing_metric_domains``) and surfaced as a 502. Output that is not a JSON
    object is returned unchanged so the normal validation error applies.

    Args:
        content: Raw JSON text returned by the LLM.

    Returns:
        JSON text with ``status`` "ready" when it only repeated ``intent``, top-level ``channels`` / ``exclude_channels`` moved into
        ``filters`` (a non-null value already in ``filters`` wins),
        ``metric_scope`` dropped when ``intent`` is not ``query_metric``, and
        ``domains`` extended with each known metric's registry domains, e.g.
        ``["sales"]`` + ``reconciled_roas`` → ``["sales", "marketing"]``.
    """
    try:
        data = json.loads(content)
    except (TypeError, ValueError):
        return content
    if not isinstance(data, dict):
        return content
    if data.get("status") in list(PlannerIntent) and data["status"] == data.get("intent"):
        data["status"] = PlannerStatus.READY.value  # gpt-4.1-mini, 5% số câu: ghi tên intent vào status
    misplaced = {name: data.pop(name) for name in _FILTER_FIELDS if name in data}
    if misplaced:
        filters = data.get("filters")
        if filters is None:
            filters = data["filters"] = {}
        if isinstance(filters, dict):
            for name, value in misplaced.items():
                if filters.get(name) is None:
                    filters[name] = value
        else:
            data.update(misplaced)  # unexpected filters shape: keep the original error
    ranking = data.get("ranking")
    if isinstance(ranking, dict) and None in (ranking.get("limit"), ranking.get("direction")):
        del data["ranking"]  # LLM chưa rõ số lượng / chiều: code tự đọc lại từ câu (extract_ranking) hoặc hỏi
    if "metric_scope" in data and data.get("intent") != PlannerIntent.QUERY_METRIC:
        del data["metric_scope"]
    _fill_metric_domains(data)
    return json.dumps(data, ensure_ascii=False)


def _metric_field_retry_feedback(details: list[dict]) -> str:
    feedback = []
    for item in details:
        location = item["loc"]
        if location == ("filters", "grain"):
            field, allowed, misplaced = "filters.grain", '"week", "month" hoặc null', ("campaign", "total")
        elif location == ("metric_scope",):
            field, allowed, misplaced = "metric_scope", '"campaign", "total" hoặc null', ("week", "month")
        else:
            continue
        value = item.get("input")
        # Echo only known enum tokens. Arbitrary response text is untrusted.
        invalid = f"Giá trị {json.dumps(value)} không hợp lệ" if value in misplaced else "Giá trị không hợp lệ"
        feedback.append(f"{field}: {invalid}. Chỉ dùng {allowed}.")
    if feedback:
        feedback.append(
            "Sửa trường sai theo Ticket, dùng null nếu không rõ. "
            "Giữ intent, metric, kỳ và các trường khác nếu chúng đã đúng."
        )
    return " ".join(feedback)


# Tên field lấy từ `loc` có thể là key LLM tự bịa ("sql") → chỉ echo khi là identifier ngắn, an toàn.
_SAFE_FIELD_PART = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")
_UNSAFE_FIELD = "<field không hợp lệ>"


def _field_path(location: tuple) -> str | None:
    """Return the dotted field path of an error ``loc`` ("filters.grain"), or None for a model-level error."""
    parts = [str(part) for part in location if not isinstance(part, int)]
    if not parts:
        return None
    return ".".join(parts) if all(_SAFE_FIELD_PART.fullmatch(part) for part in parts) else _UNSAFE_FIELD


def _field_retry_feedback(details: list[dict]) -> tuple[str, list[str]]:
    """Build retry hints naming each invalid field from the ValidationError ``loc``.

    Args:
        details: ``ValidationError.errors()`` items.

    Returns:
        ``(feedback, fields)``: feedback such as "Field sai: bỏ field sql; thêm field status."
        (empty when no error points at a field) and the distinct field paths, for logging.
    """
    hints: list[str] = []
    fields: list[str] = []
    for item in details:
        field = _field_path(item["loc"])
        if field is None:
            continue
        if item["type"] == "extra_forbidden":
            hint = f"bỏ field {field}"
        elif item["type"] == "missing":
            hint = f"thêm field {field}"
        else:
            hint = f"sửa field {field}"
        if hint not in hints:
            hints.append(hint)
        if field not in fields:
            fields.append(field)
    return (f"Field sai: {'; '.join(hints)}." if hints else ""), fields
