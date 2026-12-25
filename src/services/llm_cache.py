"""Record / replay cache for chat LLM answers: re-running an eval only pays for prompts that changed.

One SQLite file in front of every model ``get_llm`` builds (flag ``llm_cache`` = mode, ``llm_cache_dir`` = folder):

- ``""`` (default, shipping): off, nothing is opened.
- ``readwrite``: a hit returns the stored answer ($0, no network); a miss calls the model and stores the answer.
- ``replay``: a hit returns the stored answer; a miss raises ``LLMCacheMissError`` (never touches the network),
  so CI / refactors replay a recorded live run for $0 and a changed prompt fails loudly instead of paying.

Key = sha256(model params incl. temperature / tools / response format, the full prompt, the **slot**).
The slot (``CACHE_SLOT``, default 0) is set per eval repeat: repeat 1 and repeat 2 of one case are two
independent samples, so FLAKY cases stay FLAKY on replay instead of collapsing onto one stored answer.

Hits are served with token counts zeroed and ``response_metadata["llm_cache"] = "hit"``: the eval cost table
and the app's daily $ alert (both priced from ``usage_metadata``) count them as $0.
``STATS`` counts hits / misses / writes for the eval report: replay with misses > 0 means the run is not a
faithful replay (callers that fail safe on an LLM error would otherwise hide the miss).

Not for production: ``active_cache`` refuses any mode when ``APP_ENV=production``.
"""

import hashlib
import logging
import sqlite3
import threading
import warnings
from collections import Counter
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from langchain_core.caches import RETURN_VAL_TYPE, BaseCache
from langchain_core.load import dumps, loads
from langchain_core.messages import AIMessage
from langchain_core.outputs import ChatGeneration, Generation

from src.config import get_settings
from src.flags import flag

logger = logging.getLogger("ai20k.llm_cache")

MODES = ("", "readwrite", "replay")
CACHE_SLOT: ContextVar[int] = ContextVar("llm_cache_slot", default=0)
STATS: Counter = Counter()  # hit / miss / write, this process

# Details too: a kept ``cache_read`` with 0 input tokens priced as negative dollars (live replay 2026-12-16).
_ZERO_USAGE = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0, "input_token_details": {}, "output_token_details": {}}


NOT_RECORDED = "llm_not_recorded"  # PlannerError reason: retrying cannot help, unlike a provider failure


class LLMCacheMissError(RuntimeError):
    """``replay`` mode and the prompt was never recorded: the network is not called."""


def cache_key(prompt: str, llm_string: str, slot: int) -> str:
    """Hex sha256 of model params NUL prompt NUL slot."""
    return hashlib.sha256(f"{llm_string}\0{prompt}\0{slot}".encode()).hexdigest()


class LLMCache(BaseCache):
    """SQLite-backed LangChain cache with a strict replay mode.

    Args:
        path: SQLite file (parent folders are created). Shared safely by eval worker processes
            (SQLite serialises writers; same key → same answer, so ``INSERT OR REPLACE`` races are harmless).
        mode: ``readwrite`` or ``replay``.
    """

    def __init__(self, path: str | Path, mode: str) -> None:
        if mode not in ("readwrite", "replay"):
            raise ValueError(f"llm_cache mode must be readwrite or replay, got {mode!r}")
        self.path = Path(path)
        self.mode = mode
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._db = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS answers (key TEXT PRIMARY KEY, value TEXT NOT NULL,"
            " created_at TEXT DEFAULT CURRENT_TIMESTAMP)"
        )
        self._db.commit()

    def lookup(self, prompt: str, llm_string: str) -> RETURN_VAL_TYPE | None:
        key = cache_key(prompt, llm_string, CACHE_SLOT.get())
        with self._lock:
            row = self._db.execute("SELECT value FROM answers WHERE key = ?", (key,)).fetchone()
        if row is None:
            STATS["miss"] += 1
            if self.mode == "replay":
                raise LLMCacheMissError(f"llm_cache replay: prompt not recorded (key {key[:12]}, slot {CACHE_SLOT.get()})")
            return None
        STATS["hit"] += 1
        return [_as_hit(g) for g in _load(row[0])]

    def update(self, prompt: str, llm_string: str, return_val: RETURN_VAL_TYPE) -> None:
        key = cache_key(prompt, llm_string, CACHE_SLOT.get())
        with self._lock:
            self._db.execute("INSERT OR REPLACE INTO answers (key, value) VALUES (?, ?)", (key, dumps(return_val)))
            self._db.commit()
        STATS["write"] += 1

    def clear(self, **kwargs: Any) -> None:
        with self._lock:
            self._db.execute("DELETE FROM answers")
            self._db.commit()


def _load(text: str) -> list:
    # Only the classes a chat answer is made of: a tampered file cannot make loads() build anything else.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # loads() is marked beta in langchain-core
        return loads(text, allowed_objects=[ChatGeneration, Generation, AIMessage])


def _as_hit(generation: Any) -> Any:
    message = getattr(generation, "message", None)
    if isinstance(message, AIMessage):
        generation.message = message.model_copy(
            update={
                "usage_metadata": {**(message.usage_metadata or {}), **_ZERO_USAGE},
                "response_metadata": {**message.response_metadata, "llm_cache": "hit"},
            }
        )
    return generation


_CACHES: dict[tuple[str, str], LLMCache] = {}
_CACHES_LOCK = threading.Lock()


def active_cache() -> LLMCache | None:
    """The cache ``get_llm`` attaches to its models, per the flags; None when ``llm_cache`` is off.

    Raises:
        ValueError: unknown mode, production, or a mode without ``llm_cache_dir`` (fail loudly, never cache silently elsewhere).
    """
    mode = str(flag("llm_cache"))
    if mode not in MODES:
        raise ValueError(f"LLM_CACHE={mode!r}: use one of readwrite, replay (empty = off)")
    if not mode:
        return None
    if get_settings().app_env == "production":
        raise ValueError("LLM_CACHE is an eval / dev tool: it must stay empty when APP_ENV=production")
    folder = str(flag("llm_cache_dir"))
    if not folder:
        raise ValueError("LLM_CACHE is on but LLM_CACHE_DIR is empty: say where the recordings live")
    key = (mode, str(Path(folder).resolve()))
    with _CACHES_LOCK:
        if key not in _CACHES:
            _CACHES[key] = LLMCache(Path(folder) / "llm_answers.sqlite", mode)
            logger.info("llm_cache on mode=%s path=%s", mode, _CACHES[key].path)
        return _CACHES[key]
