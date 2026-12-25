"""Retrieve the few-shot Planner examples closest to a ticket question.

The example bank lives in ``planner_examples.yaml`` (AR02 development split plus
synthetic SYN_* cases). Retrieval is cosine similarity over embeddings, computed in
pure Python, optionally capped per ``(intent, status)`` group.
"""

import asyncio
import json
import math
from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass
from pathlib import Path

import yaml
from langchain_openai import OpenAIEmbeddings

from src.agents.embedding_cache import EmbeddingCache
from src.config import get_settings, llm_api_key
from src.flags import flag, registry
from src.services.llm import ensure_llm_allowed, provider_model
from src.services.llm_cache import LLMCacheMissError
from src.services.llm_transport import region_retry_client

EXAMPLES_PATH = Path(__file__).with_name("planner_examples.yaml")
EMBEDDING_MODEL = registry()["embedding_model"].default  # nguồn: catalog/flags.yaml

Embedder = Callable[[list[str]], Awaitable[list[list[float]]]]


@dataclass(frozen=True)
class PlannerExample:
    """One few-shot example: a ticket and the Planner JSON expected for it.

    Attributes:
        id: Case id, e.g. ``"AR02_04"`` (AR02 development) or ``"SYN_03"`` (synthetic).
        question: Ticket question shown to the Planner.
        grain: Ticket grain (``"week"`` / ``"month"``), or None when the ticket omits it.
        output: Expected Planner output as compact JSON text.
        period_hint: Ticket ``period_hint`` (e.g. ``"2026-04"``), or None when absent.
        note: Rule explaining a non-ready answer (bank documentation, not shown to
            the Planner); None for ready examples.
    """

    id: str
    question: str
    grain: str | None
    output: str
    period_hint: str | None = None
    note: str | None = None

    def ticket_json(self) -> str:
        """Return the ticket as compact JSON, as the Planner receives it.

        Returns:
            JSON text with ``question`` and, only when set, ``grain`` and
            ``period_hint``, e.g. ``{"question":"So sánh ... tuần 2/2026.","grain":"week"}``.
        """
        ticket = {"question": self.question}
        if self.grain is not None:
            ticket["grain"] = self.grain
        if self.period_hint is not None:
            ticket["period_hint"] = self.period_hint
        return json.dumps(ticket, ensure_ascii=False, separators=(",", ":"))

    @property
    def group(self) -> tuple[str | None, str | None]:
        """Return the ``(intent, status)`` pair of the expected output.

        Returns:
            E.g. ``("UC03", "ready")`` or ``(None, "unsupported")``.
        """
        output = json.loads(self.output)
        return output.get("intent"), output.get("status")


def load_examples(path: Path = EXAMPLES_PATH) -> tuple[PlannerExample, ...]:
    """Load the few-shot example bank from YAML.

    Args:
        path: YAML file with a top-level ``examples`` list.

    Returns:
        Examples in file order.

    Raises:
        KeyError: An entry lacks ``id``, ``question`` or ``output``.
    """
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return tuple(
        PlannerExample(
            id=entry["id"],
            question=entry["question"],
            grain=entry.get("grain"),
            output=entry["output"],
            period_hint=entry.get("period_hint"),
            note=entry.get("note"),
        )
        for entry in data["examples"]
    )


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Return the cosine similarity of two vectors, 0.0 when either is all zeros."""
    norm = math.sqrt(math.fsum(x * x for x in a)) * math.sqrt(math.fsum(y * y for y in b))
    if norm == 0:
        return 0.0
    return math.fsum(x * y for x, y in zip(a, b, strict=True)) / norm


def select_diverse(
    ranked: Sequence[PlannerExample], k: int, max_per_group: int, *, non_ready_top_only: bool = False
) -> list[PlannerExample]:
    """Pick the first ``k`` examples in rank order, at most ``max_per_group`` per ``(intent, status)``.

    The cap keeps one dominant group (e.g. many UC03 examples) from crowding out
    closer examples of another intent. A non-ready example (unsupported /
    needs_clarification) can be copied by wording alone, so with
    ``non_ready_top_only`` it is kept only when it ranks first overall. Both
    rules are strict: there is no backfill.

    Args:
        ranked: Examples sorted by descending similarity.
        k: Maximum number of examples to return.
        max_per_group: Cap per ``PlannerExample.group``; ``<= 0`` disables the cap.
        non_ready_top_only: Drop non-ready examples below rank 1.

    Returns:
        Up to ``k`` examples in their original rank order; fewer than ``k`` when the
        rules leave too few candidates.
    """
    counts: Counter[tuple[str | None, str | None]] = Counter()
    chosen: list[PlannerExample] = []
    for rank, example in enumerate(ranked):
        if len(chosen) >= k:
            break
        if non_ready_top_only and rank > 0 and example.group[1] != "ready":
            continue
        if max_per_group > 0 and counts[example.group] >= max_per_group:
            continue
        counts[example.group] += 1
        chosen.append(example)
    return chosen


class ExampleRetriever:
    """Rank bank examples by embedding similarity to a question.

    The bank is embedded lazily on the first ``search`` and cached, so the
    embedding provider is called for the bank once per retriever instance.

    Args:
        examples: Example bank to search.
        embed: Async callable mapping texts to one vector per text.
    """

    def __init__(self, examples: Sequence[PlannerExample], embed: Embedder) -> None:
        self._examples = tuple(examples)
        self._embed = embed
        self._vectors: list[list[float]] | None = None
        self._lock = asyncio.Lock()

    async def _bank_vectors(self) -> list[list[float]]:
        """Return the cached bank embeddings, computing them on first use."""
        async with self._lock:  # concurrent first searches embed the bank only once
            if self._vectors is None:
                vectors = await self._embed([example.question for example in self._examples])
                if len(vectors) != len(self._examples):
                    raise ValueError("embedder returned a different number of vectors than texts")
                self._vectors = vectors
        return self._vectors

    async def warm(self) -> None:
        """Embed and cache the bank now, so the first ``search`` only embeds the question.

        Safe to call more than once or alongside ``search``: the bank is embedded once.
        """
        await self._bank_vectors()

    async def without(self, ids: Collection[str]) -> "ExampleRetriever":
        """Return a retriever over this bank minus the examples in ``ids``.

        Used for leave-one-out evaluation. The new retriever reuses this one's
        bank embeddings, so one retriever per case costs no extra bank embedding.

        Args:
            ids: Example ids to leave out; unknown ids are ignored.

        Returns:
            A retriever with the remaining examples and their cached vectors.
        """
        vectors = await self._bank_vectors()
        keep = [index for index, example in enumerate(self._examples) if example.id not in ids]
        other = ExampleRetriever([self._examples[index] for index in keep], self._embed)
        other._vectors = [vectors[index] for index in keep]
        return other

    async def search(
        self,
        question: str,
        k: int = 4,
        max_per_group: int = 0,
        *,
        non_ready_top_only: bool = False,
        on_top_score: Callable[[float], None] | None = None,
    ) -> list[PlannerExample]:
        """Return the ``k`` examples whose questions are closest to ``question``.

        Args:
            question: Ticket question to match.
            k: Maximum number of examples to return; ``k <= 0`` returns none.
            max_per_group: At most this many examples per ``(intent, status)``
                group (see ``select_diverse``); ``0`` keeps the plain top-k.
            non_ready_top_only: Keep a non-ready example only when it ranks first.
            on_top_score: Called with the best cosine similarity (input-shift signal, see ``input_shift``).

        Returns:
            Examples sorted by descending cosine similarity; ties keep bank order.
        """
        if k <= 0 or not self._examples:
            return []
        bank = await self._bank_vectors()
        (query,) = await self._embed([question])
        scores = [_cosine(query, vector) for vector in bank]
        ranked = sorted(range(len(scores)), key=lambda index: -scores[index])
        if on_top_score is not None:
            on_top_score(scores[ranked[0]])
        return select_diverse(
            [self._examples[index] for index in ranked], k, max_per_group, non_ready_top_only=non_ready_top_only
        )


def format_examples(examples: Sequence[PlannerExample]) -> str:
    """Render examples in the few-shot style used by ``prompts/planner.md``.

    ``note`` is documentation for the bank only and is not rendered: shown
    notes did not stop the Planner from copying a near example's status.

    Args:
        examples: Examples to render, in order.

    Returns:
        Blocks separated by a blank line, each like
        ``Ví dụ Ticket `{"question":"..."}`:`` followed by the output in backticks.
    """
    return "\n\n".join(f"Ví dụ Ticket `{example.ticket_json()}`:\n`{example.output}`" for example in examples)


def default_embedder() -> Embedder:
    """Build the production embedder backed by OpenAI ``text-embedding-3-small``.

    Returns:
        ``OpenAIEmbeddings.aembed_documents`` bound to the configured API key and ``LLM_BASE_URL``, behind the
        ``llm_kill_switch`` check on every network call, wrapped in an ``EmbeddingCache`` (in-process LRU, plus a
        SQLite file under ``rag_embedding_cache_dir`` when that flag is set). Cache hits skip the network and the
        kill switch check.
    """
    settings = get_settings()
    # Same OpenAI-compatible endpoint as the chat model (e.g. OpenRouter: EMBEDDING_MODEL=openai/text-embedding-3-small).
    model = provider_model(settings.llm_base_url, flag("embedding_model"))
    embeddings = OpenAIEmbeddings(
        model=model,
        api_key=llm_api_key(settings),
        base_url=settings.llm_base_url or None,
        http_async_client=region_retry_client(settings.llm_base_url),
        # Token-array input is OpenAI-only; other endpoints get plain strings.
        check_embedding_ctx_length=not settings.llm_base_url,
    )

    async def embed(texts: list[str]) -> list[list[float]]:
        # Kill switch checked per call (not only when built): the retriever is built once and cached.
        ensure_llm_allowed()
        if flag("llm_cache") == "replay":  # replay = $0 và không gọi mạng, embedding cũng vậy; retriever lùi về prompt gốc
            raise LLMCacheMissError("llm_cache replay: question embedding not recorded")
        return await embeddings.aembed_documents(texts)

    return EmbeddingCache(model, flag("rag_embedding_cache_dir") or None).wrap(embed)
