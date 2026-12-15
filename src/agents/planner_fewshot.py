"""Few-shot example search for the Planner, started early so it overlaps the pre-LLM steps.

``analyze_ticket`` starts the search right after the question is normalized; it then runs
while the input guards, the junk gate (an LLM call) and business-context retrieval do their
work, and ``_system_prompt`` only waits for what is left of the budget. The budget is measured
from the moment the search started, so the Planner never waits longer than before.

Every outcome is counted in ``pipeline_monitor`` (stage ``rag_examples``: ``applied`` /
``empty`` / ``timeout`` / ``error``) so a rising miss rate shows up in ``catalog/alerts.yaml``.
"""

import asyncio
import logging
from collections.abc import Awaitable
from dataclasses import dataclass, field
from time import perf_counter

from src.services.pipeline_monitor import MONITOR
from src.services.tracing import current_step

logger = logging.getLogger("ai20k.planner")

STAGE = "rag_examples"
_background_searches: set[asyncio.Task] = set()


def _finish_in_background(task: asyncio.Task) -> None:
    """Keep an abandoned example search running so the bank embedding still gets cached.

    The task is referenced until it ends (so it is not garbage-collected) and its
    exception, if any, is consumed so asyncio does not warn about it.
    """
    _background_searches.add(task)

    def done(finished: asyncio.Task) -> None:
        _background_searches.discard(finished)
        if not finished.cancelled() and finished.exception() is not None:
            logger.warning("planner_rag_background_search_failed: %r", finished.exception())

    task.add_done_callback(done)


@dataclass
class FewShotSearch:
    """A started example search: ``task`` is None when the retriever could not be built."""

    task: asyncio.Task | None
    started: float = field(default_factory=perf_counter)
    consumed: bool = False


def start(search: Awaitable[list] | None) -> FewShotSearch:
    """Schedule ``search`` now; None means the retriever was unavailable (counted as ``error``)."""
    if search is None:
        record("error")
        return FewShotSearch(None, consumed=True)
    return FewShotSearch(asyncio.ensure_future(search))


def release(search: FewShotSearch | None) -> None:
    """Hand an unconsumed search (early guard return, exception) to the background, without warnings."""
    if search is None or search.consumed or search.task is None:
        return
    search.consumed = True
    _finish_in_background(search.task)


def record(outcome: str) -> None:
    MONITOR.record(STAGE, outcome)
    current_step().event("rag_examples", outcome=outcome)


async def wait(search: FewShotSearch, budget_s: float) -> list | None:
    """Wait for the examples with what is left of ``budget_s`` (counted from the search start).

    Returns:
        The examples, or None on timeout / error (already logged and counted).
    """
    search.consumed = True
    remaining = max(0.0, budget_s - (perf_counter() - search.started))
    try:
        if search.task.done():
            examples = search.task.result()
        else:
            examples = await asyncio.wait_for(asyncio.shield(search.task), timeout=remaining)
    except TimeoutError:
        _finish_in_background(search.task)
        logger.warning("planner_rag_retrieval_timeout after %.1fs; using base prompt", budget_s)
        record("timeout")
        return None
    except Exception:  # noqa: BLE001 - retrieval must never fail the request
        logger.warning("planner_rag_retrieval_failed; using base prompt", exc_info=True)
        record("error")
        return None
    record("applied" if examples else "empty")
    return examples
