"""Analyze a Ticket before SQL template selection."""

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable, Iterable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import cache
from os import getenv
from time import perf_counter
from types import MappingProxyType
from typing import Literal, Self, TypeVar
from unicodedata import combining, normalize

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from openai import APIConnectionError, APIStatusError
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, ValidationError, field_validator, model_validator

from src.agents.agentic_rag.knowledge_base import KnowledgeBaseError, load_knowledge_base
from src.agents.agentic_rag.planner_context import (
    CONTEXT_INSTRUCTIONS,
    KnowledgeRetriever,
    RetrievalScope,
    RetrievalTrace,
    log_retrieval,
    retrieve_business_context,
)
from src.agents.capability_parameters import (
    OPERATORS,
    THRESHOLD,
    RankingParameters,
    ThresholdParameters,
    extract_ranking,
    extract_threshold,
    is_full_grain_period,
    trend_windows,
)
from src.agents.capability_registry import CAPABILITY_REGISTRY, ROAS_METRICS, MetricScope
from src.agents.example_retriever import ExampleRetriever, default_embedder, format_examples, load_examples
from src.agents.guardrails import guardrails
from src.agents.planner_channels import (  # re-export: planner.py is the facade
    _ASCII_FALSE_NEGATION,
    _ASCII_TRU,
    _ASCII_TRU_COMPOUND,
    _CHANNEL_COMPARISON,
    _CHANNEL_LABEL,
    _CHANNEL_LIST_SEPARATOR,
    _CHANNEL_SCOPE_SUGGESTION,
    _CHIP_ALL,
    _CHIP_DISPLAY_TO_CODE,
    _CHIP_EXCLUDE,
    _CHIP_INCLUDE,
    _CHIP_LINE,
    _CHIP_MAX,
    _CHIP_NAME_SEPARATOR,
    _EXCLUSION_WORDS,
    _FOLDED_CHANNEL_JOIN,
    _FOLDED_CHANNEL_LABEL,
    _FOLDED_COMPARISON,
    _FOLDED_KEEP_TAIL,
    _FOLDED_NEGATION_AFTER,
    _FOLDED_OR,
    _FOLDED_OTHER_CHANNELS,
    _FOLDED_TOPIC,
    _FOLDED_TRU_CHANNEL_JOIN,
    _FOLDED_UNCERTAIN,
    _JOINED_BY_AND,
    _JOINED_NAME,
    _KEEP_TAIL,
    _KEEP_TAILS,
    _METRIC_LABELS,
    _NEGATION_AFTER,
    _NEGATION_FILLER_WORDS,
    _NEGATION_WINDOW,
    _NEGATION_WORDS,
    _NEGATION_WORDS_ACCENTED,
    _NEGATION_WORDS_ASCII,
    _OR_WORDS,
    _OTHER_CHANNEL_SIDE,
    _TRU_FILLER_WORDS,
    _TRU_TAIL,
    _UNAVAILABLE_NAMES,
    _UNAVAILABLE_X,
    _UNCERTAIN_SCOPE,
    AVAILABLE_CHANNELS_NOTE,
    SALES_CHANNEL_FILTER_MESSAGE,
    _ascii_tru_as_exclusion,
    _ascii_tru_before_channel,
    _ascii_tru_clauses,
    _channel_scope_chip,
    _channel_scope_chips,
    _chip_channel_codes,
    _chip_clause,
    _compares_channels,
    _drop_ascii_tru_clause,
    _join_channel_names,
    _joined_to_unknown_name,
    _llm_question,
    _mentioned_channels,
    _negated,
    _negated_original,
    _parse_channel_chip,
    _read_channel_chip,
    _rewrite_ascii_tru_clauses,
    _unverified_exclude_matches,
    _unverified_include_matches,
    _validate_channel_scope,
    channel_filter_issue,
    channel_wording_issue,
    read_channel_scope,
    sales_channel_filter_issue,
    unavailable_channel_message,
    unavailable_channels,
)
from src.agents.planner_guards import PRE_LLM_GUARDS, Guard, run_pre_llm_guards
from src.agents.planner_guards.arithmetic import (  # re-export: planner.py is the facade
    _ARITHMETIC_ADJUSTMENT,
    arithmetic_adjustment_issue,
)
from src.agents.planner_guards.forecast import (  # re-export: planner.py is the facade
    _FORECAST,
    forecast_issue,
)
from src.agents.planner_guards.roas_gap_threshold import (  # re-export: planner.py is the facade
    _ABSOLUTE_ROAS_OPERATORS,
    _OPERATOR_SYMBOL,
    _RATIO_WORD_BEFORE,
    _RECONCILED_SIDE,
    _ROAS_FILTER_CHIP,
    _ROAS_FILTER_CHIP_LINE,
    _ROAS_GAP_BOTH_METRICS,
    _ROAS_GAP_CONTRAST,
    _ROAS_GAP_WORDS,
    ROAS_GAP_STANDARD_CHIP,
    _absolute_roas_thresholds,
    _has_roas_gap_evidence,
    _named_roas_metrics,
    roas_filter_chip_threshold,
    roas_gap_absolute_threshold_issue,
)
from src.agents.planner_guards.vague_criterion import (  # re-export: planner.py is the facade
    _MEASURE_WORD,
    _SPEND_VERB,
    _VAGUE_CRITERION,
    vague_criterion_issue,
)
from src.agents.planner_metrics import (  # re-export: planner.py is the facade
    _MAX_METRIC_CHIPS,
    _OUTSIDE_METRIC_SCOPE,
    _PLANNED_METRIC_REQUEST,
    _RANK_FILLER_WORDS,
    _RANK_SUBJECT,
    _approved_metric_vocabulary,
    _confusable_metrics,
    _fill_metric_domains,
    _literal_metric_label,
    _metric_chips,
    _metric_clarification,
    _metric_in_family,
    _metric_label_matches,
    _metric_text,
    _metric_vocabulary,
    _MetricVocabulary,
    _only_metric_request_words,
    _outside_single_metric,
    _query_metric_issue,
    _rank_without_metric,
    _resolved_by_clarification,
    _sales_only,
    _unqualified_metric_terms,
    metric_display_name,
)
from src.agents.planner_models import (  # re-export: planner.py is the facade
    AnalysisFilters,
    MetricVerification,
    PlannerAnalysis,
    PlannerError,
    PlannerRun,
    PlannerTicket,
)
from src.agents.planner_patterns import (  # re-export: planner.py is the facade
    _AMBIGUOUS_TT,
    _AMBIGUOUS_TT_SUGGESTION,
    _BARE_MONTH_RANGE,
    _CHANNEL_MENTION,
    _CHANNEL_SCOPE,
    _DATE_TOKEN,
    _DOTTED_MONTH,
    _ENGLISH_MONTHS,
    _EXCLUSION_PREFIX,
    _INCLUSION_PREFIX,
    _METRIC_CLARIFICATION,
    _METRIC_REQUEST_WORDS,
    _MONTH_LIST,
    _MONTH_NAM,
    _MONTH_WORD,
    _MONTH_WORDS,
    _PUBLIC_AMBIGUOUS_METRIC_TERMS,
    _QUARTER_FIRST_MONTH,
    _QUARTER_TO_MONTH,
    _QUERY_METRIC_COMPATIBILITY_LABELS,
    _ROAS_GAP_LABEL,
    _SHORT_YEAR_AFTER_NAM,
    _YEAR_TAIL,
    PERIOD_TOKEN,
    Grain,
    Period,
    _expand_short_years,
    _first,
    _keep_tail_regex,
    _short_year,
    _spell_out_periods,
    _strip_accents,
    channel_names_pattern,
)
from src.agents.planner_periods import (  # re-export: planner.py is the facade
    _COVERAGE_ONLY_WORDS,
    _CUMULATIVE_WORDS,
    _HINT_TOKEN,
    _MAX_PERIOD_CHIPS,
    _PARTIAL_MONTH,
    _PER_PERIOD_WORDS,
    _PERIOD_ROLE_PREFIX,
    _PERIOD_ROLE_SUFFIX,
    _RANGE_SEPARATOR,
    _ROMAN_QUARTERS,
    _SHARED_MONTH_YEAR,
    _TREND_MONTH_RANGE,
    PERIOD_ROLE,
    RATIO_TOKEN,
    TARGET_LABELS,
    _calendar_window,
    _covered_months,
    _cumulative_wording,
    _full_year,
    _inside_one_period,
    _iso_window,
    _non_contiguous_periods,
    _parse_date,
    _partial_grain_period,
    _period_chips,
    _unsupported_period_coverage_issue,
    asks_cumulative_range,
    explicit_low_ratio,
    explicit_period_roles,
    period_coverage_issue,
    resolve_periods,
    resolve_trend_range,
    ticket_periods,
)
from src.agents.planner_validation import (  # re-export: planner.py is the facade
    _CAMPAIGN_SCOPE,
    _ERROR_CODE,
    _FILTER_FIELDS,
    _NON_CONTIGUOUS_SUM_SUGGESTION,
    _NOT_SINGLE_VALUE,
    _OTHER_CLARIFICATION,
    _PERIOD_CLARIFICATION,
    _ROAS_GAP_CHOICES,
    _SAFE_FIELD_PART,
    _UNSAFE_FIELD,
    _channel_scope_candidate,
    _explicit_roas_gap,
    _field_path,
    _field_retry_feedback,
    _metric_field_retry_feedback,
    _missing_slot_clarification,
    _relocate_misplaced_fields,
    _slot_proposal,
    _validate_analysis,
    safe_error_detail,
)
from src.agents.prompts import load_prompt
from src.agents.query_registry import (
    CHANNEL_ALIASES,
    DOMAIN_REGISTRY,
    EXCLUSION_CHANNELS,
    METRIC_REGISTRY,
    UNAVAILABLE_CHANNELS,
    Domain,
    PlannerIntent,
    canonical_channel,
    catalog_channel,
    data_coverage,
    normalize_channels,
)
from src.agents.question_aliases import CHANNEL_DISPLAY, normalize_question
from src.models.schemas import PlannerStatus
from src.services.llm import LLMBudgetExceededError, get_llm, llm_budget

logger = logging.getLogger("ai20k.planner")


def _prompt() -> str:
    catalog = {
        "domains": sorted(DOMAIN_REGISTRY),
        "intents": sorted(CAPABILITY_REGISTRY),
        "metrics": {name: sorted(metric.domains) for name, metric in METRIC_REGISTRY.items()},
        "channel_ids": sorted(EXCLUSION_CHANNELS),
    }
    return (
        load_prompt("planner.md")
        .replace("{{catalog}}", json.dumps(catalog))
        .replace("{{schema}}", json.dumps(PlannerAnalysis.model_json_schema()))
    )


_RAG_EXAMPLES_K = 4
_RAG_EXAMPLES_TIMEOUT_SECONDS = 1.5
_background_searches: set[asyncio.Task] = set()


def _finish_in_background(task: asyncio.Task) -> None:
    """Keep a timed-out example search running so the bank embedding still gets cached.

    The task is referenced until it ends (so it is not garbage-collected) and its
    exception, if any, is consumed so asyncio does not warn about it.
    """
    _background_searches.add(task)

    def done(finished: asyncio.Task) -> None:
        _background_searches.discard(finished)
        if not finished.cancelled() and finished.exception() is not None:
            logger.warning("planner_rag_background_search_failed: %r", finished.exception())

    task.add_done_callback(done)
_RAG_HEADING = "Ví dụ gần nhất với Ticket này:"


def _rag_enabled() -> bool:
    """Return True when the experimental few-shot retrieval flag ``PLANNER_RAG_EXAMPLES=1`` is set."""
    return getenv("PLANNER_RAG_EXAMPLES") == "1"


_RAG_MAX_PER_GROUP_DEFAULT = 2


def _rag_max_per_group() -> int:
    """Return the per-``(intent, status)`` example cap from ``PLANNER_RAG_MAX_PER_GROUP``.

    Returns:
        The env value as an int (``0`` = plain top-k), or 2 when unset or invalid.
    """
    raw = getenv("PLANNER_RAG_MAX_PER_GROUP")
    if raw is None:
        return _RAG_MAX_PER_GROUP_DEFAULT
    try:
        return int(raw)
    except ValueError:
        logger.warning("invalid PLANNER_RAG_MAX_PER_GROUP=%r; using %d", raw, _RAG_MAX_PER_GROUP_DEFAULT)
        return _RAG_MAX_PER_GROUP_DEFAULT


def _rag_non_ready_top_only() -> bool:
    """Return False only when ``PLANNER_RAG_NON_READY_TOP1=0``; non-ready examples then rank freely."""
    return getenv("PLANNER_RAG_NON_READY_TOP1") != "0"


@cache
def _default_retriever() -> ExampleRetriever:
    """Build the shared retriever once: bundled example bank + OpenAI embedder."""
    return ExampleRetriever(load_examples(), default_embedder())


async def warm_example_bank() -> None:
    """Embed the shared example bank at startup when ``PLANNER_RAG_EXAMPLES=1``.

    A cold bank embed (~2.5s) is longer than the retrieval timeout, so without this the
    first ticket after a deploy falls back to the base prompt. Failures are only logged
    (``planner_rag_warm_failed``): the first search then embeds the bank as before.
    """
    if not _rag_enabled():
        return
    try:
        await _default_retriever().warm()
    except Exception:
        logger.warning("planner_rag_warm_failed", exc_info=True)


async def _system_prompt(question: str, retriever: ExampleRetriever | None) -> str:
    """Build the Planner system prompt, optionally ending with retrieved few-shot examples.

    With ``PLANNER_RAG_EXAMPLES`` off this is exactly ``_prompt()``. With it on, the top
    ``_RAG_EXAMPLES_K`` examples closest to ``question`` are appended at the end,
    at most ``PLANNER_RAG_MAX_PER_GROUP`` (default 2) per ``(intent, status)``;
    a non-ready example is kept only when it ranks first, unless
    ``PLANNER_RAG_NON_READY_TOP1=0``.
    Retrieval is best effort: an error, or a search slower than
    ``_RAG_EXAMPLES_TIMEOUT_SECONDS``, is logged and the base prompt is used, so
    an embedding outage or a slow provider never turns into a 502. A timed-out
    search keeps running in the background, so the first (cold) bank embedding
    is still cached for the next ticket instead of being cancelled every time.

    Args:
        question: Ticket question used as the retrieval query.
        retriever: Retriever to use; None falls back to the shared default one.

    Returns:
        The system prompt text.
    """
    base = _prompt()
    if not _rag_enabled():
        return base
    search = asyncio.ensure_future(
        (retriever or _default_retriever()).search(
            question,
            k=_RAG_EXAMPLES_K,
            max_per_group=_rag_max_per_group(),
            non_ready_top_only=_rag_non_ready_top_only(),
        )
    )
    try:
        examples = await asyncio.wait_for(asyncio.shield(search), timeout=_RAG_EXAMPLES_TIMEOUT_SECONDS)
    except TimeoutError:
        _finish_in_background(search)
        logger.warning("planner_rag_retrieval_timeout after %.1fs; using base prompt", _RAG_EXAMPLES_TIMEOUT_SECONDS)
        return base
    except Exception:  # noqa: BLE001 - retrieval must never fail the request
        logger.warning("planner_rag_retrieval_failed; using base prompt", exc_info=True)
        return base
    if not examples:
        return base
    return f"{base}\n\n{_RAG_HEADING}\n\n{format_examples(examples)}"


async def _verify_query_metric(
    ticket: PlannerTicket,
    analysis: PlannerAnalysis,
    llm: Runnable | None,
    scope: RetrievalScope | None,
) -> PlannerAnalysis:
    """Check that a ready query_metric asks for the metric the Planner chose.

    The verifier grades the Planner's answer instead of classifying the question again:
    it sees only the question, the chosen metric and the definitions of that metric and
    its confusable ones, with a short dedicated prompt.

    Args:
        ticket: Ticket as sent to the LLM (``_llm_question`` folds channel-chip lines into
            one line, #127); the question is sent unmasked, channels and periods are
            ignored by instruction (other guards check them).
        analysis: Ready query_metric analysis from the Planner.
        llm: Injected runnable, or None for the "classify" model (temperature 0).
        scope: Caller's Knowledge scope, which limits the definitions sent.

    Returns:
        ``analysis`` unchanged on a ``match`` verdict naming the same metric, otherwise
        ``needs_clarification`` (``other_metric``, ``unclear``, missing definitions, output
        that fails ``MetricVerification`` or a provider failure; the last two are logged
        apart as ``..._invalid_output`` / ``..._unavailable``). The verifier never makes a
        ticket ``unsupported``.

        Chips carry the metric to pick (#133): ``Dùng <Planner metric>.`` then
        ``Dùng <verifier metric>.`` when the verifier names another metric that has a
        definition (one chip when both are the same); ``unclear`` or a verifier failure gives
        the Planner metric then its confusable metrics. Missing knowledge or a Planner metric
        without definition keeps the generic prompt.
    """
    clarification = PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=[_METRIC_CLARIFICATION])
    vocabulary = _metric_vocabulary(scope)

    def ask(metrics: list[str]) -> PlannerAnalysis:
        chips = _metric_chips(metrics, vocabulary)
        return PlannerAnalysis(status=PlannerStatus.NEEDS_CLARIFICATION, suggestions=chips or [_METRIC_CLARIFICATION])

    try:
        knowledge = await asyncio.to_thread(load_knowledge_base)
        documents = knowledge.documents_for_indexing(
            role=scope.role if scope else "manager",
            allowed_domains=scope.domains if scope else DOMAIN_REGISTRY,
        )
        definitions = {
            document.related_metrics[0]: f"{document.title}: {document.content}"
            for document in documents
            if document.category == "metric" and len(document.related_metrics) == 1
        }
    except KnowledgeBaseError:
        logger.warning("planner_metric_verification_knowledge_unavailable")
        return clarification

    metric = analysis.metrics[0]
    if metric not in definitions:
        return clarification
    shown = [metric, *_confusable_metrics(metric, vocabulary, definitions)]
    payload = {
        "question": ticket.question.strip(),
        "planner_metric": metric,
        "definitions": {name: definitions[name] for name in shown},
    }
    messages = [
        SystemMessage(content=load_prompt("metric_verifier.md")),
        HumanMessage(content=json.dumps(payload, ensure_ascii=False)),
    ]
    try:
        decision, _, _ = await run_classifier(messages, llm, MetricVerification.model_validate_json, max_attempts=1)
    except PlannerError as exc:
        # Pilot cần tách verifier trả rác (#108 output validation) khỏi lỗi provider / mạng.
        if str(exc) == "invalid_planner_output":
            logger.warning(
                "planner_metric_verification_invalid_output errors=%s", ",".join(exc.validation_errors),
            )
        else:
            logger.warning("planner_metric_verification_unavailable")
        return ask(shown)

    logger.info(
        "planner_metric_verification verdict=%s planner_metric=%s verifier_metric=%s",
        decision.verdict, metric, decision.metric,
    )
    if decision.verdict == "match" and decision.metric == metric:
        return analysis
    if decision.verdict != "unclear" and decision.metric in definitions:
        # "other_metric" (hoặc "match" lệch metric): Planner trước, metric verifier sau; trùng → 1 chip.
        return ask([metric, decision.metric])
    return ask(shown)


async def analyze_ticket(
    ticket: PlannerTicket,
    *,
    llm: Runnable | None = None,
    observe_response: Callable[[object, float], None] | None = None,
    knowledge_scope: RetrievalScope | None = None,
    knowledge_retriever: KnowledgeRetriever | None = None,
    observe_retrieval: Callable[[RetrievalTrace], None] | None = None,
    retriever: ExampleRetriever | None = None,
) -> PlannerRun:
    """Classify a ticket and independently confirm ready single-metric queries.

    The optional observer receives each raw response and provider duration in seconds.
    When ``PLANNER_RAG_EXAMPLES=1``, few-shot examples from ``retriever`` (or the shared
    default retriever) are appended to the system prompt; otherwise it is ignored.
    The question is rewritten once into a working copy: ``normalize_question`` first
    ("T9/26 ko tinh gg" → "tháng 9/2026 không tính Google"; on by default,
    ``PLANNER_NORMALIZE=0`` turns it off), then short years ("năm 26" → "năm 2026").
    That copy feeds every code guard; the caller's ``ticket`` is left untouched for display.
    The LLM calls (Planner and verifier) get the same copy, except that clarification lines
    holding a channel chip are first folded into one line by ``_llm_question`` (#127).
    """
    guardrails.log_injection_markers(ticket.question, source="planner")  # chỉ log, không chặn
    question = ticket.question
    if getenv("PLANNER_NORMALIZE", "1") != "0":
        question = normalize_question(question)
    # Nở năm ngắn sau normalize để "thang 11 nam 26" (không dấu) cũng thành "năm 2026".
    ticket = ticket.model_copy(update={"question": _expand_short_years(question)})
    # Luật deterministic trước LLM (registry: src/agents/planner_guards/__init__.py) → không tốn lượt LLM.
    if issue := run_pre_llm_guards(ticket.question, knowledge_scope):
        return PlannerRun(issue, 0, ())
    # #127: câu có chip kênh → gửi LLM bản 1 dòng; check bằng code (decode / _validate_analysis) vẫn dùng `ticket`.
    llm_ticket = ticket.model_copy(update={"question": _llm_question(ticket.question)})
    context = None
    trace = RetrievalTrace("disabled")
    if getenv("PLANNER_RAG_ENABLED") == "1":
        context, trace = await retrieve_business_context(ticket.question, knowledge_scope, knowledge_retriever)
        log_retrieval(trace)
    if observe_retrieval is not None:
        observe_retrieval(trace)

    system_prompt = await _system_prompt(ticket.question, retriever)
    ticket_payload = llm_ticket.model_dump_json(exclude_none=True)
    if context is not None:
        system_prompt = f"{system_prompt}\n\n{CONTEXT_INSTRUCTIONS}"
        ticket_payload = json.dumps(
            {"ticket": json.loads(ticket_payload), **json.loads(context)}, ensure_ascii=False, separators=(",", ":"),
        )
    messages = [SystemMessage(content=system_prompt), HumanMessage(content=ticket_payload)]

    def decode(content: str) -> PlannerAnalysis:
        return _validate_analysis(
            PlannerAnalysis.model_validate_json(_relocate_misplaced_fields(content)), ticket,
            knowledge_scope=knowledge_scope,
        )

    async def classify() -> PlannerRun:
        return await _classify_and_verify(list(messages), llm, decode, observe_response, llm_ticket, knowledge_scope)

    strong = getenv("PLANNER_CASCADE_MODEL", DEFAULT_CASCADE_MODEL).strip()
    if not strong or llm is not None:  # cascade chỉ áp cho provider thật; llm inject (test/eval echo) giữ nguyên
        return await classify()
    try:
        run = await classify()
    except PlannerError as exc:
        if not _cascade_error(str(exc)):
            raise
        logger.info("planner_cascade_escalate reason=%s model=%s", exc, strong)
        return await _escalate(classify, strong)
    if run.analysis.status != PlannerStatus.NEEDS_CLARIFICATION:
        return run
    logger.info("planner_cascade_escalate reason=needs_clarification model=%s", strong)
    try:
        return await _escalate(classify, strong)
    except (PlannerError, LLMBudgetExceededError) as exc:
        logger.warning("planner_cascade_failed reason=%s", type(exc).__name__)
        return run  # model mạnh lỗi → giữ câu hỏi lại của model rẻ


# Cascade (FrugalGPT): model rẻ trả lời trước; chỉ gọi PLANNER_CASCADE_MODEL khi nó hỏi lại hoặc lỗi output / 5xx.
# Mặc định bật (AR12 full 107 @585fefe: 97 → 104 PASS, 0 🟢 rớt, $0.0005 → $0.00079/câu-lượt). PLANNER_CASCADE_MODEL= (rỗng) để tắt.
DEFAULT_CASCADE_MODEL = "gpt-4.1-mini"
_classify_model: ContextVar[str | None] = ContextVar("planner_classify_model", default=None)


def _cascade_error(reason: str) -> bool:
    return reason == "invalid_planner_output" or reason.startswith("provider_http_5")


async def _escalate(classify: Callable[[], Awaitable[PlannerRun]], model: str) -> PlannerRun:
    token = _classify_model.set(model)
    try:
        return await classify()
    finally:
        _classify_model.reset(token)


async def _classify_and_verify(
    messages: list[SystemMessage | HumanMessage],
    llm: Runnable | None,
    decode: Callable[[str], PlannerAnalysis],
    observe_response: Callable[[object, float], None] | None,
    llm_ticket: PlannerTicket,
    knowledge_scope: RetrievalScope | None,
) -> PlannerRun:
    analysis, attempts, errors = await run_classifier(messages, llm, decode, observe_response=observe_response)
    if analysis.status == PlannerStatus.READY and analysis.intent == PlannerIntent.QUERY_METRIC:
        analysis = await _verify_query_metric(llm_ticket, analysis, llm, knowledge_scope)
    elif analysis.proposed is not None:
        # Ứng viên đề xuất qua cùng verifier như query_metric READY; verifier bác → bỏ, chỉ hỏi lại như cũ.
        try:
            verified = await _verify_query_metric(llm_ticket, analysis.proposed, llm, knowledge_scope)
        except LLMBudgetExceededError:
            # Hết trần LLM/ngày ở lượt verifier phụ: không biến câu hỏi lại đã có thành 429.
            logger.info("planner_proposal_dropped reason=llm_budget")
            return PlannerRun(analysis.with_proposal(None), attempts, errors)
        if verified.status == PlannerStatus.READY:
            logger.info("planner_proposal_created metric=%s", verified.metrics[0])
            analysis = analysis.with_proposal(verified)
        else:
            logger.info("planner_proposal_dropped reason=verifier")
            analysis = analysis.with_proposal(None)
    return PlannerRun(analysis, attempts, errors)


_Classification = TypeVar("_Classification")


async def run_classifier(
    messages: list[SystemMessage | HumanMessage],
    llm: Runnable | None,
    decode: Callable[[str], _Classification],
    *,
    observe_response: Callable[[object, float], None] | None = None,
    max_attempts: int = 2,
) -> tuple[_Classification, int, tuple[str, ...]]:
    # Chỉ LLM thật (tự tạo qua get_llm) mới tốn quota; stub / llm inject không đếm.
    metered = llm is None
    try:
        if llm is None:
            model = _classify_model.get()
            classify_llm = get_llm("classify", max_retries=0, model=model) if model else get_llm("classify", max_retries=0)
            llm = classify_llm.bind(response_format={"type": "json_object"})
    except Exception:
        raise PlannerError("provider_configuration_failed", attempts=0) from None

    errors: list[str] = []
    for attempt in range(1, max_attempts + 1):
        if metered:
            llm_budget.consume()  # LLM10: hết lượt ngày → LLMBudgetExceededError (429), không gọi LLM
        started = perf_counter() if observe_response is not None else 0.0
        try:
            response = await llm.ainvoke(messages)  # Gửi message đến llm và đợi phản hồi
        except APIStatusError as exc:
            raise PlannerError(f"provider_http_{exc.status_code}", attempt, tuple(errors)) from None
        except APIConnectionError:
            raise PlannerError("provider_connection_failed", attempt, tuple(errors)) from None
        except Exception:
            raise PlannerError("provider_request_failed", attempt, tuple(errors)) from None
        feedback = ""
        try:
            content = response.content  # kết quả
            if observe_response is not None:
                observe_response(content, perf_counter() - started)
            if not isinstance(content, str):
                raise ValueError("expected_json_text")
            return decode(content), attempt, tuple(errors)
        except ValidationError as exc:
            details = exc.errors(include_url=False)
            error = ",".join(sorted({item["type"] for item in details}))
            feedback, fields = _field_retry_feedback(details)
            if exc.title == PlannerAnalysis.__name__:
                feedback = " ".join(part for part in (feedback, _metric_field_retry_feedback(details)) if part)
            logger.warning(
                "planner_invalid_output schema=%s attempt=%s errors=%s fields=%s",
                exc.title, attempt, error, ",".join(fields),
            )
        except ValueError as exc:
            error = str(exc)
        errors.append(error)
        retry = f"Phản hồi trước không hợp lệ ({error}). Trả lại JSON đúng schema."
        messages.append(SystemMessage(content=f"{retry} {feedback}" if feedback else retry))
    raise PlannerError("invalid_planner_output", attempts=max_attempts, validation_errors=tuple(errors))
