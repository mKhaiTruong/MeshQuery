"""Analyze a Ticket before SQL template selection."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import replace
from functools import cache
from time import perf_counter
from typing import TypeVar

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable
from openai import APIConnectionError, APIStatusError
from pydantic import ValidationError

from src.agents import input_shift
from src.agents import planner_fewshot as fewshot
from src.agents.agentic_rag.knowledge_base import KnowledgeBaseError, shared_knowledge_base
from src.agents.agentic_rag.planner_context import (
    CONTEXT_INSTRUCTIONS,
    KnowledgeRetriever,
    RetrievalScope,
    RetrievalTrace,
    log_retrieval,
    retrieve_business_context,
)
from src.agents.ask_back_buttons import with_buttons
from src.agents.capability_registry import CAPABILITY_REGISTRY
from src.agents.changed_subject import replace_changed_subject
from src.agents.channel_split import as_campaign_question
from src.agents.example_retriever import ExampleRetriever, default_embedder, format_examples, load_examples
from src.agents.guardrails import guardrails
from src.agents.manager_amount import split_manager_amount, with_manager_amount
from src.agents.planner_channels import _ASCII_TRU as _ASCII_TRU
from src.agents.planner_channels import _ASCII_TRU_COMPOUND as _ASCII_TRU_COMPOUND
from src.agents.planner_channels import _CHANNEL_COMPARISON as _CHANNEL_COMPARISON
from src.agents.planner_channels import _CHANNEL_LABEL as _CHANNEL_LABEL
from src.agents.planner_channels import _CHANNEL_LIST_SEPARATOR as _CHANNEL_LIST_SEPARATOR
from src.agents.planner_channels import _CHANNEL_SCOPE_SUGGESTION as _CHANNEL_SCOPE_SUGGESTION
from src.agents.planner_channels import _CHIP_ALL as _CHIP_ALL
from src.agents.planner_channels import _CHIP_DISPLAY_TO_CODE as _CHIP_DISPLAY_TO_CODE
from src.agents.planner_channels import _CHIP_EXCLUDE as _CHIP_EXCLUDE
from src.agents.planner_channels import _CHIP_INCLUDE as _CHIP_INCLUDE
from src.agents.planner_channels import _CHIP_LINE as _CHIP_LINE
from src.agents.planner_channels import _CHIP_MAX as _CHIP_MAX
from src.agents.planner_channels import _CHIP_NAME_SEPARATOR as _CHIP_NAME_SEPARATOR
from src.agents.planner_channels import _EXCLUSION_WORDS as _EXCLUSION_WORDS
from src.agents.planner_channels import _FOLDED_CHANNEL_JOIN as _FOLDED_CHANNEL_JOIN
from src.agents.planner_channels import _FOLDED_CHANNEL_LABEL as _FOLDED_CHANNEL_LABEL
from src.agents.planner_channels import _FOLDED_COMPARISON as _FOLDED_COMPARISON
from src.agents.planner_channels import _FOLDED_KEEP_TAIL as _FOLDED_KEEP_TAIL
from src.agents.planner_channels import _FOLDED_NEGATION_AFTER as _FOLDED_NEGATION_AFTER
from src.agents.planner_channels import _FOLDED_OR as _FOLDED_OR
from src.agents.planner_channels import _FOLDED_OTHER_CHANNELS as _FOLDED_OTHER_CHANNELS
from src.agents.planner_channels import _FOLDED_TOPIC as _FOLDED_TOPIC
from src.agents.planner_channels import _FOLDED_TRU_CHANNEL_JOIN as _FOLDED_TRU_CHANNEL_JOIN
from src.agents.planner_channels import _FOLDED_UNCERTAIN as _FOLDED_UNCERTAIN
from src.agents.planner_channels import _JOINED_BY_AND as _JOINED_BY_AND
from src.agents.planner_channels import _JOINED_NAME as _JOINED_NAME
from src.agents.planner_channels import _KEEP_TAIL as _KEEP_TAIL
from src.agents.planner_channels import _KEEP_TAILS as _KEEP_TAILS
from src.agents.planner_channels import _NEGATION_AFTER as _NEGATION_AFTER
from src.agents.planner_channels import _NEGATION_FILLER_WORDS as _NEGATION_FILLER_WORDS
from src.agents.planner_channels import _NEGATION_WINDOW as _NEGATION_WINDOW
from src.agents.planner_channels import _NEGATION_WORDS as _NEGATION_WORDS
from src.agents.planner_channels import _NEGATION_WORDS_ACCENTED as _NEGATION_WORDS_ACCENTED
from src.agents.planner_channels import _NEGATION_WORDS_ASCII as _NEGATION_WORDS_ASCII
from src.agents.planner_channels import _OR_WORDS as _OR_WORDS
from src.agents.planner_channels import _OTHER_CHANNEL_SIDE as _OTHER_CHANNEL_SIDE
from src.agents.planner_channels import _TRU_FILLER_WORDS as _TRU_FILLER_WORDS
from src.agents.planner_channels import _TRU_TAIL as _TRU_TAIL
from src.agents.planner_channels import _UNAVAILABLE_NAMES as _UNAVAILABLE_NAMES
from src.agents.planner_channels import _UNAVAILABLE_X as _UNAVAILABLE_X
from src.agents.planner_channels import _UNCERTAIN_SCOPE as _UNCERTAIN_SCOPE
from src.agents.planner_channels import AVAILABLE_CHANNELS_NOTE as AVAILABLE_CHANNELS_NOTE
from src.agents.planner_channels import SALES_CHANNEL_FILTER_MESSAGE as SALES_CHANNEL_FILTER_MESSAGE
from src.agents.planner_channels import _ascii_tru_as_exclusion as _ascii_tru_as_exclusion
from src.agents.planner_channels import _ascii_tru_before_channel as _ascii_tru_before_channel
from src.agents.planner_channels import _ascii_tru_clauses as _ascii_tru_clauses
from src.agents.planner_channels import _channel_scope_chip as _channel_scope_chip
from src.agents.planner_channels import _channel_scope_chips as _channel_scope_chips
from src.agents.planner_channels import _chip_channel_codes as _chip_channel_codes
from src.agents.planner_channels import _chip_clause as _chip_clause
from src.agents.planner_channels import _compares_channels as _compares_channels
from src.agents.planner_channels import _drop_ascii_tru_clause as _drop_ascii_tru_clause
from src.agents.planner_channels import _join_channel_names as _join_channel_names
from src.agents.planner_channels import _joined_to_unknown_name as _joined_to_unknown_name
from src.agents.planner_channels import _llm_question as _llm_question
from src.agents.planner_channels import _mentioned_channels as _mentioned_channels
from src.agents.planner_channels import _negated as _negated
from src.agents.planner_channels import _negated_original as _negated_original
from src.agents.planner_channels import _parse_channel_chip as _parse_channel_chip
from src.agents.planner_channels import _read_channel_chip as _read_channel_chip
from src.agents.planner_channels import _rewrite_ascii_tru_clauses as _rewrite_ascii_tru_clauses
from src.agents.planner_channels import _unverified_exclude_matches as _unverified_exclude_matches
from src.agents.planner_channels import _unverified_include_matches as _unverified_include_matches
from src.agents.planner_channels import _validate_channel_scope as _validate_channel_scope
from src.agents.planner_channels import channel_filter_issue as channel_filter_issue
from src.agents.planner_channels import channel_wording_issue as channel_wording_issue
from src.agents.planner_channels import read_channel_scope as read_channel_scope
from src.agents.planner_channels import sales_channel_filter_issue as sales_channel_filter_issue
from src.agents.planner_channels import unavailable_channel_message as unavailable_channel_message
from src.agents.planner_channels import unavailable_channels as unavailable_channels
from src.agents.planner_code_decides import SLOT_INSTRUCTION, code_decides_enabled, read_answer
from src.agents.planner_fewshot import FewShotSearch
from src.agents.planner_fewshot import _background_searches as _background_searches  # re-export
from src.agents.planner_fewshot import _finish_in_background as _finish_in_background
from src.agents.planner_guards import run_pre_llm_guards
from src.agents.planner_guards.arithmetic import arithmetic_adjustment_issue as arithmetic_adjustment_issue
from src.agents.planner_guards.blackwall import warned
from src.agents.planner_guards.forecast import _FORECAST as _FORECAST  # re-export: planner.py is the facade
from src.agents.planner_guards.forecast import forecast_issue as forecast_issue
from src.agents.planner_guards.junk_input import junk_filter_enabled, junk_input_issue
from src.agents.planner_guards.roas_gap_threshold import _OPERATOR_SYMBOL as _OPERATOR_SYMBOL
from src.agents.planner_guards.roas_gap_threshold import _RATIO_WORD_BEFORE as _RATIO_WORD_BEFORE
from src.agents.planner_guards.roas_gap_threshold import _RECONCILED_SIDE as _RECONCILED_SIDE
from src.agents.planner_guards.roas_gap_threshold import _ROAS_FILTER_CHIP as _ROAS_FILTER_CHIP
from src.agents.planner_guards.roas_gap_threshold import _ROAS_FILTER_CHIP_LINE as _ROAS_FILTER_CHIP_LINE
from src.agents.planner_guards.roas_gap_threshold import _ROAS_GAP_CONTRAST as _ROAS_GAP_CONTRAST
from src.agents.planner_guards.roas_gap_threshold import _ROAS_GAP_WORDS as _ROAS_GAP_WORDS
from src.agents.planner_guards.roas_gap_threshold import ROAS_GAP_STANDARD_CHIP as ROAS_GAP_STANDARD_CHIP
from src.agents.planner_guards.roas_gap_threshold import _absolute_roas_thresholds as _absolute_roas_thresholds
from src.agents.planner_guards.roas_gap_threshold import _has_roas_gap_evidence as _has_roas_gap_evidence
from src.agents.planner_guards.roas_gap_threshold import _named_roas_metrics as _named_roas_metrics
from src.agents.planner_guards.roas_gap_threshold import roas_filter_chip_threshold as roas_filter_chip_threshold
from src.agents.planner_guards.roas_gap_threshold import (
    roas_gap_absolute_threshold_issue as roas_gap_absolute_threshold_issue,
)
from src.agents.planner_guards.vague_criterion import _SPEND_VERB as _SPEND_VERB
from src.agents.planner_guards.vague_criterion import _VAGUE_CRITERION as _VAGUE_CRITERION
from src.agents.planner_guards.vague_criterion import vague_criterion_issue as vague_criterion_issue
from src.agents.planner_metrics import _MAX_METRIC_CHIPS as _MAX_METRIC_CHIPS  # re-export: planner.py is the facade
from src.agents.planner_metrics import _OUTSIDE_METRIC_SCOPE as _OUTSIDE_METRIC_SCOPE
from src.agents.planner_metrics import _PLANNED_METRIC_REQUEST as _PLANNED_METRIC_REQUEST
from src.agents.planner_metrics import _RANK_FILLER_WORDS as _RANK_FILLER_WORDS
from src.agents.planner_metrics import _RANK_SUBJECT as _RANK_SUBJECT
from src.agents.planner_metrics import _approved_metric_vocabulary as _approved_metric_vocabulary
from src.agents.planner_metrics import _confusable_metrics as _confusable_metrics
from src.agents.planner_metrics import _fill_metric_domains as _fill_metric_domains
from src.agents.planner_metrics import _literal_metric_label as _literal_metric_label
from src.agents.planner_metrics import _metric_chips as _metric_chips
from src.agents.planner_metrics import _metric_clarification as _metric_clarification
from src.agents.planner_metrics import _metric_in_family as _metric_in_family
from src.agents.planner_metrics import _metric_label_matches as _metric_label_matches
from src.agents.planner_metrics import _metric_text as _metric_text
from src.agents.planner_metrics import _metric_vocabulary as _metric_vocabulary
from src.agents.planner_metrics import _MetricVocabulary as _MetricVocabulary
from src.agents.planner_metrics import _only_metric_request_words as _only_metric_request_words
from src.agents.planner_metrics import _outside_single_metric as _outside_single_metric
from src.agents.planner_metrics import _query_metric_issue as _query_metric_issue
from src.agents.planner_metrics import _rank_without_metric as _rank_without_metric
from src.agents.planner_metrics import _resolved_by_clarification as _resolved_by_clarification
from src.agents.planner_metrics import _sales_only as _sales_only
from src.agents.planner_metrics import _unqualified_metric_terms as _unqualified_metric_terms
from src.agents.planner_metrics import metric_display_name as metric_display_name
from src.agents.planner_models import AnalysisFilters as AnalysisFilters  # re-export: planner.py is the facade
from src.agents.planner_models import MetricVerification as MetricVerification
from src.agents.planner_models import PlannerAnalysis as PlannerAnalysis
from src.agents.planner_models import PlannerError as PlannerError
from src.agents.planner_models import PlannerRun as PlannerRun
from src.agents.planner_models import PlannerTicket as PlannerTicket
from src.agents.planner_models import RefusalVerification
from src.agents.planner_patterns import _AMBIGUOUS_TT as _AMBIGUOUS_TT  # re-export: planner.py is the facade
from src.agents.planner_patterns import _AMBIGUOUS_TT_SUGGESTION as _AMBIGUOUS_TT_SUGGESTION
from src.agents.planner_patterns import _BARE_MONTH_RANGE as _BARE_MONTH_RANGE
from src.agents.planner_patterns import _CHANNEL_MENTION as _CHANNEL_MENTION
from src.agents.planner_patterns import _CHANNEL_SCOPE as _CHANNEL_SCOPE
from src.agents.planner_patterns import _DATE_TOKEN as _DATE_TOKEN
from src.agents.planner_patterns import _DOTTED_MONTH as _DOTTED_MONTH
from src.agents.planner_patterns import _ENGLISH_MONTHS as _ENGLISH_MONTHS
from src.agents.planner_patterns import _EXCLUSION_PREFIX as _EXCLUSION_PREFIX
from src.agents.planner_patterns import _INCLUSION_PREFIX as _INCLUSION_PREFIX
from src.agents.planner_patterns import _METRIC_CLARIFICATION as _METRIC_CLARIFICATION
from src.agents.planner_patterns import _METRIC_REQUEST_WORDS as _METRIC_REQUEST_WORDS
from src.agents.planner_patterns import _MONTH_LIST as _MONTH_LIST
from src.agents.planner_patterns import _MONTH_NAM as _MONTH_NAM
from src.agents.planner_patterns import _MONTH_WORD as _MONTH_WORD
from src.agents.planner_patterns import _MONTH_WORDS as _MONTH_WORDS
from src.agents.planner_patterns import _PUBLIC_AMBIGUOUS_METRIC_TERMS as _PUBLIC_AMBIGUOUS_METRIC_TERMS
from src.agents.planner_patterns import _QUARTER_FIRST_MONTH as _QUARTER_FIRST_MONTH
from src.agents.planner_patterns import _QUARTER_TO_MONTH as _QUARTER_TO_MONTH
from src.agents.planner_patterns import _QUERY_METRIC_COMPATIBILITY_LABELS as _QUERY_METRIC_COMPATIBILITY_LABELS
from src.agents.planner_patterns import _ROAS_GAP_LABEL as _ROAS_GAP_LABEL
from src.agents.planner_patterns import _SHORT_YEAR_AFTER_NAM as _SHORT_YEAR_AFTER_NAM
from src.agents.planner_patterns import _YEAR_TAIL as _YEAR_TAIL
from src.agents.planner_patterns import PERIOD_TOKEN as PERIOD_TOKEN
from src.agents.planner_patterns import Grain as Grain
from src.agents.planner_patterns import Period as Period
from src.agents.planner_patterns import _expand_short_years as _expand_short_years
from src.agents.planner_patterns import _first as _first
from src.agents.planner_patterns import _keep_tail_regex as _keep_tail_regex
from src.agents.planner_patterns import _short_year as _short_year
from src.agents.planner_patterns import _spell_out_periods as _spell_out_periods
from src.agents.planner_patterns import _strip_accents as _strip_accents
from src.agents.planner_patterns import channel_names_pattern as channel_names_pattern
from src.agents.planner_patterns import resolve_this_year
from src.agents.planner_periods import _CUMULATIVE_WORDS as _CUMULATIVE_WORDS
from src.agents.planner_periods import _HINT_TOKEN as _HINT_TOKEN
from src.agents.planner_periods import _MAX_PERIOD_CHIPS as _MAX_PERIOD_CHIPS
from src.agents.planner_periods import _PARTIAL_MONTH as _PARTIAL_MONTH
from src.agents.planner_periods import _PER_PERIOD_WORDS as _PER_PERIOD_WORDS
from src.agents.planner_periods import _PERIOD_ROLE_PREFIX as _PERIOD_ROLE_PREFIX
from src.agents.planner_periods import _PERIOD_ROLE_SUFFIX as _PERIOD_ROLE_SUFFIX
from src.agents.planner_periods import _RANGE_SEPARATOR as _RANGE_SEPARATOR
from src.agents.planner_periods import _ROMAN_QUARTERS as _ROMAN_QUARTERS
from src.agents.planner_periods import _SHARED_MONTH_YEAR as _SHARED_MONTH_YEAR
from src.agents.planner_periods import _TREND_MONTH_RANGE as _TREND_MONTH_RANGE
from src.agents.planner_periods import PERIOD_ROLE as PERIOD_ROLE
from src.agents.planner_periods import RATIO_TOKEN as RATIO_TOKEN
from src.agents.planner_periods import TARGET_LABELS as TARGET_LABELS
from src.agents.planner_periods import _calendar_window as _calendar_window
from src.agents.planner_periods import _covered_months as _covered_months
from src.agents.planner_periods import _cumulative_wording as _cumulative_wording
from src.agents.planner_periods import _full_year as _full_year
from src.agents.planner_periods import _inside_one_period as _inside_one_period
from src.agents.planner_periods import _iso_window as _iso_window
from src.agents.planner_periods import _non_contiguous_periods as _non_contiguous_periods
from src.agents.planner_periods import _parse_date as _parse_date
from src.agents.planner_periods import _partial_grain_period as _partial_grain_period
from src.agents.planner_periods import _period_chips as _period_chips
from src.agents.planner_periods import _unsupported_period_coverage_issue as _unsupported_period_coverage_issue
from src.agents.planner_periods import asks_in_weeks
from src.agents.planner_periods import explicit_low_ratio as explicit_low_ratio
from src.agents.planner_periods import explicit_period_roles as explicit_period_roles
from src.agents.planner_periods import period_coverage_issue as period_coverage_issue
from src.agents.planner_periods import range_intent as range_intent
from src.agents.planner_periods import replace_by_answered_range as replace_by_answered_range
from src.agents.planner_periods import replace_uncovered_period as replace_uncovered_period
from src.agents.planner_periods import resolve_periods as resolve_periods
from src.agents.planner_periods import resolve_trend_range as resolve_trend_range
from src.agents.planner_periods import ticket_periods as ticket_periods
from src.agents.planner_validation import _CAMPAIGN_SCOPE as _CAMPAIGN_SCOPE  # re-export: planner.py is the facade
from src.agents.planner_validation import _ERROR_CODE as _ERROR_CODE
from src.agents.planner_validation import _FILTER_FIELDS as _FILTER_FIELDS
from src.agents.planner_validation import _NON_CONTIGUOUS_SUM_SUGGESTION as _NON_CONTIGUOUS_SUM_SUGGESTION
from src.agents.planner_validation import _NOT_SINGLE_VALUE as _NOT_SINGLE_VALUE
from src.agents.planner_validation import _OTHER_CLARIFICATION as _OTHER_CLARIFICATION
from src.agents.planner_validation import _PERIOD_CLARIFICATION as _PERIOD_CLARIFICATION
from src.agents.planner_validation import _ROAS_GAP_CHOICES as _ROAS_GAP_CHOICES
from src.agents.planner_validation import _SAFE_FIELD_PART as _SAFE_FIELD_PART
from src.agents.planner_validation import _UNSAFE_FIELD as _UNSAFE_FIELD
from src.agents.planner_validation import _channel_scope_candidate as _channel_scope_candidate
from src.agents.planner_validation import _explicit_roas_gap as _explicit_roas_gap
from src.agents.planner_validation import _field_path as _field_path
from src.agents.planner_validation import _field_retry_feedback as _field_retry_feedback
from src.agents.planner_validation import _metric_field_retry_feedback as _metric_field_retry_feedback
from src.agents.planner_validation import _missing_slot_clarification as _missing_slot_clarification
from src.agents.planner_validation import _relocate_misplaced_fields as _relocate_misplaced_fields
from src.agents.planner_validation import _slot_proposal as _slot_proposal
from src.agents.planner_validation import _validate_analysis as _validate_analysis
from src.agents.planner_validation import safe_error_detail as safe_error_detail
from src.agents.prompts import load_prompt
from src.agents.query_registry import (
    DOMAIN_REGISTRY,
    EXCLUSION_CHANNELS,
    METRIC_REGISTRY,
    PlannerIntent,
    as_of_date,
)
from src.agents.question_aliases import normalize_question
from src.agents.question_frames import forget, frame_version, read_frame, recall, remember
from src.agents.range_signs import read_range_sign
from src.agents.second_opinion import MATCH, UNLISTED, metric_opinion, refusal_opinion
from src.flags import flag, registry
from src.models.manager_amount import ManagerAmount
from src.models.schemas import PlannerStatus
from src.services.llm import LLMBudgetExceededError, get_llm, llm_budget
from src.services.llm_cache import NOT_RECORDED, LLMCacheMissError
from src.services.llm_transport import refusal
from src.services.tracing import GUARDRAIL, current_step, node, traced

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
# Budget for the few-shot search, counted from its start (it runs alongside guards / junk gate / context).
# 2026-12-15, 62 uncached questions via OpenRouter: p50 0.9s, p90 1.3-1.9s, p95 3.4-3.8s, max 6.2s.
# 1.5s missed 15% of questions (and missed few-shot went with every failing smoke repeat); 4.0s misses ~3%.
_RAG_EXAMPLES_TIMEOUT_SECONDS = 4.0
_RAG_HEADING = "Ví dụ gần nhất với Ticket này:"


def _rag_enabled() -> bool:
    """Return True when the experimental few-shot retrieval flag ``PLANNER_RAG_EXAMPLES=1`` is set."""
    return flag("rag_examples")


_RAG_MAX_PER_GROUP_DEFAULT = 2


def _rag_max_per_group() -> int:
    """Return the per-``(intent, status)`` example cap from ``PLANNER_RAG_MAX_PER_GROUP``.

    Returns:
        The env value as an int (``0`` = plain top-k), or 2 when unset or invalid.
    """
    return flag("rag_max_per_group")


def _rag_non_ready_top_only() -> bool:
    """Return False only when ``PLANNER_RAG_NON_READY_TOP1=0``; non-ready examples then rank freely."""
    return flag("rag_non_ready_top1")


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


def _start_example_search(question: str, retriever: ExampleRetriever | None) -> FewShotSearch | None:
    """Start the few-shot search for ``question`` now; None when ``PLANNER_RAG_EXAMPLES`` is off.

    Started by ``analyze_ticket`` right after normalization so it overlaps the guards / junk
    gate / business context; ``_system_prompt`` then waits only for the rest of the budget.
    """
    if not _rag_enabled():
        return None
    try:
        active = retriever or _default_retriever()
    except Exception:  # noqa: BLE001 - e.g. no API key for the embedder: same fallback as a failed search
        logger.warning("planner_rag_retriever_unavailable; using base prompt", exc_info=True)
        return fewshot.start(None)
    return fewshot.start(active.search(
        question, k=_RAG_EXAMPLES_K, max_per_group=_rag_max_per_group(), non_ready_top_only=_rag_non_ready_top_only(),
        on_top_score=input_shift.record,
    ))


async def _system_prompt(question: str, retriever: ExampleRetriever | None, search: FewShotSearch | None = None) -> str:
    """Build the Planner system prompt, optionally ending with retrieved few-shot examples.

    With ``PLANNER_RAG_EXAMPLES`` off this is exactly ``_prompt()``. With it on, the top
    ``_RAG_EXAMPLES_K`` examples closest to ``question`` are appended at the end,
    at most ``PLANNER_RAG_MAX_PER_GROUP`` (default 2) per ``(intent, status)``;
    a non-ready example is kept only when it ranks first, unless
    ``PLANNER_RAG_NON_READY_TOP1=0``.
    Retrieval is best effort: an error, or a search not done within
    ``_RAG_EXAMPLES_TIMEOUT_SECONDS`` of its start, is logged and the base prompt is used, so
    an embedding outage or a slow provider never turns into a 502. A timed-out
    search keeps running in the background, so the first (cold) bank embedding
    is still cached for the next ticket instead of being cancelled every time.

    Args:
        question: Ticket question used as the retrieval query (when ``search`` is None).
        retriever: Retriever to use; None falls back to the shared default one.
        search: Search already started by ``_start_example_search``; None starts one here.

    Returns:
        The system prompt text.
    """
    base = _prompt()
    search = search or _start_example_search(question, retriever)
    if search is None or search.task is None:
        return base
    examples = await fewshot.wait(search, _RAG_EXAMPLES_TIMEOUT_SECONDS)
    if not examples:
        return base
    return f"{base}\n\n{_RAG_HEADING}\n\n{format_examples(examples)}"


@traced("planner.verify_query_metric", inputs=lambda ticket, analysis, *_, **__: analysis)
async def _verify_query_metric(
    ticket: PlannerTicket,
    analysis: PlannerAnalysis,
    llm: Runnable | None,
    scope: RetrievalScope | None,
    asked: str,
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
        asked: The Manager's own words, for the decision model: aliases turn "chi tiền thuê văn phòng" into ad spend.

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
        knowledge = await asyncio.to_thread(shared_knowledge_base)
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
    if llm is None and (choice := await metric_opinion(asked, metric, shown[1:], definitions)):
        if choice == MATCH:
            return analysis
        return ask([metric, choice] if choice in definitions else [metric, *(n for n in definitions if n != metric)] if choice == UNLISTED else shown)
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


@traced("planner.analyze_ticket", inputs=lambda ticket, **_: ticket.question, output=lambda run: run.analysis)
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
    An amount the Manager adds / subtracts ("trừ đi 20 triệu") is taken out of the copy by code and put back on the
    result (``manager_amount.py``), so the LLM can neither drop nor compute it.
    """
    guardrails.log_injection_markers(ticket.question, source="planner")  # chỉ log, không chặn
    raw_question = ticket.question
    ticket, amount = _working_copy(ticket)
    # LLM inject (test / eval echo / stub) không đụng bộ nhớ: câu trả lời giả không được lẫn vào câu thật.
    frame = read_frame(ticket) if llm is None and flag("question_frames") else None
    version = frame_version(_prompt(), knowledge_scope) if frame else ""
    run = await recall(frame, version, ticket, knowledge_scope) if frame else None
    if run is None:
        run = await _analyze_normalized(
            ticket, raw_question, llm, observe_response, knowledge_scope, knowledge_retriever, observe_retrieval, retriever,
        )
        if frame:
            await remember(frame, version, run)
    return replace(run, analysis=await warned(with_manager_amount(run.analysis, amount, ticket.question), raw_question, ask_model=llm is None))


async def forget_question(ticket: PlannerTicket) -> None:
    """Analyst changed or refused the plan of ``ticket`` (as typed): stop reusing its reading for other months."""
    if flag("question_frames"):
        await forget(_working_copy(ticket)[0])


def _working_copy(ticket: PlannerTicket) -> tuple[PlannerTicket, ManagerAmount | None]:
    """Return the normalized ticket every guard and LLM call reads, and the Manager's amount taken out of it."""
    question = ticket.question
    with node("planner.normalize", input=question) as step:
        if flag("normalize"):
            question = read_range_sign(question, normalize_question)
        # Nở năm ngắn sau normalize để "thang 11 nam 26" (không dấu) cũng thành "năm 2026".
        # "năm nay" / "tháng 11 này" → năm của as_of_date (HO1: K02 K21 K36 K45), trước khi nở năm ngắn.
        question = resolve_this_year(question, as_of_date().year)
        # Kỳ ngoài dữ liệu + dòng trả lời chọn kỳ khác → thay kỳ cũ, không để LLM đọc thành so sánh 2 kỳ.
        question, amount = split_manager_amount(replace_by_answered_range(replace_uncovered_period(replace_changed_subject(_expand_short_years(question)))))
        ticket = ticket.model_copy(update={"question": question})
        step.output(ticket.question)
    return ticket, amount


async def _analyze_normalized(
    ticket: PlannerTicket,
    raw_question: str,
    llm: Runnable | None,
    observe_response: Callable[[object, float], None] | None,
    knowledge_scope: RetrievalScope | None,
    knowledge_retriever: KnowledgeRetriever | None,
    observe_retrieval: Callable[[RetrievalTrace], None] | None,
    retriever: ExampleRetriever | None,
) -> PlannerRun:
    """Guards → few-shot + context → Planner LLM for a question ``analyze_ticket`` has already normalized."""
    # Few-shot chạy song song với guard / junk gate / business context; _system_prompt chỉ chờ phần ngân sách còn lại.
    few_shot = _start_example_search(ticket.question, retriever)
    try:
        # Luật deterministic trước LLM (registry: src/agents/planner_guards/__init__.py) → không tốn lượt LLM.
        with node("planner.input_guards", kind=GUARDRAIL, input=ticket.question) as step:
            issue = run_pre_llm_guards(ticket.question, knowledge_scope)
            step.output(issue or "pass")
        if issue:
            return PlannerRun(with_buttons(issue, ticket), 0, ())
        # Câu nhảm (không có yêu cầu dữ liệu) → unsupported chung; đo trên câu gốc như POC junk-input-filter.
        if junk_filter_enabled():
            with node("planner.junk_gate", kind=GUARDRAIL, input=raw_question) as step:
                issue = await junk_input_issue(raw_question)
                step.output(issue or "pass")
            if issue:
                return PlannerRun(issue, 0, ())
        # #127: câu có chip kênh → gửi LLM bản 1 dòng; check bằng code (decode / _validate_analysis) vẫn dùng `ticket`.
        # Màn Manager luôn gửi grain "month": câu nói theo tuần mà để nguyên thì LLM thấy mâu thuẫn và hỏi lại (ladder Q10).
        grain = "week" if asks_in_weeks(ticket.question) else ticket.grain
        llm_ticket = ticket.model_copy(update={"question": _llm_question(as_campaign_question(ticket.question)), "grain": grain})
        context = None
        trace = RetrievalTrace("disabled")
        if flag("rag_enabled"):
            context, trace = await retrieve_business_context(ticket.question, knowledge_scope, knowledge_retriever)
            log_retrieval(trace)
        if observe_retrieval is not None:
            observe_retrieval(trace)

        system_prompt = await _system_prompt(ticket.question, retriever, few_shot)
    finally:
        fewshot.release(few_shot)  # guard trả sớm / lỗi → để search chạy nền, không cảnh báo
    if code_decides_enabled():
        system_prompt = f"{system_prompt}\n\n{SLOT_INSTRUCTION}"
    ticket_payload = llm_ticket.model_dump_json(exclude_none=True)
    if context is not None:
        system_prompt = f"{system_prompt}\n\n{CONTEXT_INSTRUCTIONS}"
        ticket_payload = json.dumps(
            {"ticket": json.loads(ticket_payload), **json.loads(context)}, ensure_ascii=False, separators=(",", ":"),
        )
    messages = [SystemMessage(content=system_prompt), HumanMessage(content=ticket_payload)]

    def decode(content: str) -> PlannerAnalysis:
        return read_answer(content, ticket, knowledge_scope)

    async def classify() -> PlannerRun:
        return await _classify_and_verify(list(messages), llm, decode, observe_response, llm_ticket, knowledge_scope, raw_question)

    strong = flag("cascade_model")
    if not strong or llm is not None:  # cascade chỉ áp cho provider thật; llm inject (test/eval echo) giữ nguyên
        return await classify()
    try:
        run = await classify()
    except PlannerError as exc:
        if not _cascade_error(str(exc)):
            raise
        logger.info("planner_cascade_escalate reason=%s model=%s", exc, strong)
        current_step().event("cascade_escalate", reason=str(exc), model=strong)
        return await _escalate(classify, strong)
    if run.analysis.status == PlannerStatus.UNSUPPORTED and flag("refusal_verifier"):
        return await _review_refusal(run, ticket.question, classify, strong, raw_question)
    if run.analysis.status != PlannerStatus.NEEDS_CLARIFICATION or run.analysis.proposed is not None:
        return run  # hỏi lại kèm "Ý bạn là: …": code đã đọc đủ, chỉ chờ Manager bấm Yes → model mạnh trả lời cũng ra đúng câu đó
    logger.info("planner_cascade_escalate reason=needs_clarification model=%s", strong)
    current_step().event("cascade_escalate", reason="needs_clarification", model=strong)
    try:
        return await _escalate(classify, strong)
    except (PlannerError, LLMBudgetExceededError) as exc:
        logger.warning(
            "planner_cascade_failed reason=%s errors=%s", type(exc).__name__,
            ",".join(getattr(exc, "validation_errors", ()) or ()),
        )
        return run  # model mạnh lỗi → giữ câu hỏi lại của model rẻ


# Cascade (FrugalGPT): model rẻ trả lời trước; chỉ gọi PLANNER_CASCADE_MODEL khi nó hỏi lại hoặc lỗi output / 5xx.
# Mặc định bật (AR12 full 107 @585fefe: 97 → 104 PASS, 0 🟢 rớt, $0.0005 → $0.00079/câu-lượt). PLANNER_CASCADE_MODEL= (rỗng) để tắt.
DEFAULT_CASCADE_MODEL = registry()["cascade_model"].default  # nguồn: catalog/flags.yaml
# Refusal verifier (prompts/refusal_verifier.md): mini từ chối → 4.1-mini prompt hẹp chọn out_of_scope / needs_info,
# needs_info mới chạy lại planner trên model mạnh. Mặc định bật (HO1 23 câu từ chối: +5 🟢, AR12 25: 0 rớt, rẻ hơn
# leo thang thẳng). PLANNER_REFUSAL_VERIFIER=0 để tắt.
_classify_model: ContextVar[str | None] = ContextVar("planner_classify_model", default=None)


def _cascade_error(reason: str) -> bool:
    return reason == "invalid_planner_output" or reason.startswith("provider_http_5")


@traced("planner.review_refusal", inputs=lambda run, question, *_: run.analysis, output=lambda run: run.analysis)
async def _review_refusal(
    run: PlannerRun, question: str, classify: Callable[[], Awaitable[PlannerRun]], strong: str, asked: str,
) -> PlannerRun:
    """Cheap model refused: a narrow verifier on ``strong`` decides out_of_scope (keep) vs needs_info (re-plan).

    The one-pass decision model is asked first (on ``asked``, the Manager's own words), the ``strong`` LLM only when that one is off or failed.
    Any verifier / strong-model failure keeps the cheap refusal.
    """
    token = _classify_model.set(strong)
    try:
        verdict = await refusal_opinion(asked)
        if verdict is None:
            messages = [
                SystemMessage(content=load_prompt("refusal_verifier.md")),
                HumanMessage(content=json.dumps({"question": question.strip()}, ensure_ascii=False)),
            ]
            decision, _, _ = await run_classifier(messages, None, RefusalVerification.model_validate_json, max_attempts=1)
            verdict = decision.verdict
            logger.info("planner_refusal_verifier verdict=%s reason=%s", verdict, decision.reason)
    except (PlannerError, LLMBudgetExceededError) as exc:
        logger.warning("planner_refusal_verifier_failed reason=%s", type(exc).__name__)
        return run
    finally:
        _classify_model.reset(token)
    if verdict == "out_of_scope":
        return run
    try:
        return await _escalate(classify, strong)
    except (PlannerError, LLMBudgetExceededError) as exc:
        logger.warning("planner_cascade_failed reason=%s", type(exc).__name__)
        return run


@traced("planner.cascade_escalate", inputs=lambda classify, model: model, output=lambda run: run.analysis)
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
    asked: str,
) -> PlannerRun:
    accepted = ""

    def keep(content: str) -> PlannerAnalysis:
        nonlocal accepted
        result, accepted = decode(content), content
        return result

    analysis, attempts, errors = await run_classifier(messages, llm, keep, observe_response=observe_response)
    if analysis.status == PlannerStatus.READY and analysis.intent == PlannerIntent.QUERY_METRIC:
        analysis = await _verify_query_metric(llm_ticket, analysis, llm, knowledge_scope, asked)
    elif analysis.proposed is not None and analysis.proposed.intent != PlannerIntent.QUERY_METRIC:
        pass  # verifier chỉ chấm query_metric; ứng viên khác (UC03 đoán năm) đã qua full READY validation
    elif analysis.proposed is not None:
        # Ứng viên đề xuất qua cùng verifier như query_metric READY; verifier bác → bỏ, chỉ hỏi lại như cũ.
        try:
            verified = await _verify_query_metric(llm_ticket, analysis.proposed, llm, knowledge_scope, asked)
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
    return PlannerRun(analysis, attempts, errors, accepted)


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
            reason = refusal(exc) or f"provider_http_{exc.status_code}"
            raise PlannerError(reason, attempt, tuple(errors)) from None
        except LLMCacheMissError:
            raise PlannerError(NOT_RECORDED, attempt, tuple(errors)) from None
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
