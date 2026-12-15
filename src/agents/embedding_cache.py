"""Cache embeddings so a repeated text never goes back to the network.

Two layers, checked in order before the real embedder:

1. In-process LRU keyed by ``(model, text)``: a question asked again in the same
   process costs 0 ms.
2. Optional disk cache (flag ``rag_embedding_cache_dir``, empty = off): one SQLite
   file per model under that directory, rows keyed by ``sha256(model + text)``.
   Shared by the bank and query embeddings and by concurrent processes (eval
   ``--workers 4``): SQLite serialises writers, ``INSERT OR REPLACE`` makes a
   race harmless (same key → same vector). A corrupt or unreadable file is
   logged once and the disk layer is turned off for this cache; it never raises.

Kill switch: only the wrapped embedder touches the network, and it checks
``ensure_llm_allowed`` itself. Cache hits make no provider call, so they are
served even with ``LLM_KILL_SWITCH=1`` (the Planner LLM call is blocked anyway).
"""

import hashlib
import json
import logging
import re
import sqlite3
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from pathlib import Path

logger = logging.getLogger("ai20k.embedding_cache")

Embedder = Callable[[list[str]], Awaitable[list[list[float]]]]

DEFAULT_LRU_SIZE = 4096


def cache_key(model: str, text: str) -> str:
    """Return the disk key of ``text`` embedded by ``model``: hex sha256 of ``model`` NUL ``text``."""
    return hashlib.sha256(f"{model}\0{text}".encode()).hexdigest()


class EmbeddingCache:
    """LRU + optional SQLite cache in front of one embedding model.

    Args:
        model: Model name, part of every key (a model change never reuses vectors).
        cache_dir: Directory for the SQLite file; None or empty disables the disk layer
            (no file is opened or created).
        lru_size: Max texts kept in memory.
    """

    def __init__(self, model: str, cache_dir: str | Path | None = None, lru_size: int = DEFAULT_LRU_SIZE) -> None:
        self.model = model
        self._lru: OrderedDict[str, list[float]] = OrderedDict()
        self._lru_size = lru_size
        self._path: Path | None = None
        if cache_dir:
            safe = re.sub(r"[^A-Za-z0-9._-]", "_", model)
            self._path = Path(cache_dir) / f"{safe}.sqlite"

    @property
    def path(self) -> Path | None:
        """SQLite file in use, or None when the disk layer is off (or was turned off after an error)."""
        return self._path

    def _disable_disk(self, exc: Exception) -> None:
        logger.warning("embedding_cache_disk_disabled path=%s error=%r", self._path, exc)
        self._path = None

    def _connect(self) -> sqlite3.Connection:
        assert self._path is not None
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path, timeout=10)
        conn.execute("CREATE TABLE IF NOT EXISTS embeddings (key TEXT PRIMARY KEY, vector TEXT NOT NULL)")
        return conn

    def _disk_get(self, keys: list[str]) -> dict[str, list[float]]:
        if self._path is None or not keys:
            return {}
        try:
            conn = self._connect()
            try:
                found: dict[str, list[float]] = {}
                for start in range(0, len(keys), 500):  # stay under SQLite's bound-parameter limit
                    chunk = keys[start : start + 500]
                    marks = ",".join("?" * len(chunk))
                    rows = conn.execute(f"SELECT key, vector FROM embeddings WHERE key IN ({marks})", chunk)
                    for key, raw in rows:
                        vector = json.loads(raw)
                        if isinstance(vector, list):
                            found[key] = [float(x) for x in vector]
                return found
            finally:
                conn.close()
        except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
            self._disable_disk(exc)
            return {}

    def _disk_put(self, items: dict[str, list[float]]) -> None:
        if self._path is None or not items:
            return
        try:
            conn = self._connect()
            try:
                with conn:
                    conn.executemany(
                        "INSERT OR REPLACE INTO embeddings (key, vector) VALUES (?, ?)",
                        [(key, json.dumps(vector)) for key, vector in items.items()],
                    )
            finally:
                conn.close()
        except (sqlite3.Error, OSError) as exc:
            self._disable_disk(exc)

    def _remember(self, text: str, vector: list[float]) -> None:
        self._lru[text] = vector
        self._lru.move_to_end(text)
        while len(self._lru) > self._lru_size:
            self._lru.popitem(last=False)

    def wrap(self, embed: Embedder) -> Embedder:
        """Return an embedder that serves cached texts and sends only the misses to ``embed`` (one batch)."""

        async def cached(texts: list[str]) -> list[list[float]]:
            result: dict[str, list[float]] = {}
            for text in texts:
                if text in self._lru:
                    self._lru.move_to_end(text)
                    result[text] = self._lru[text]
            missing = list(dict.fromkeys(text for text in texts if text not in result))
            if missing:
                keys = {text: cache_key(self.model, text) for text in missing}
                on_disk = self._disk_get(list(keys.values()))
                for text in missing:
                    if keys[text] in on_disk:
                        result[text] = on_disk[keys[text]]
                network = [text for text in missing if text not in result]
                if network:
                    vectors = await embed(network)
                    if len(vectors) != len(network):
                        raise ValueError("embedder returned a different number of vectors than texts")
                    fresh = dict(zip(network, vectors, strict=True))
                    result.update(fresh)
                    self._disk_put({keys[text]: vector for text, vector in fresh.items()})
                for text in missing:
                    self._remember(text, result[text])
            return [result[text] for text in texts]

        return cached
