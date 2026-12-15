"""Layer 6 (skeleton): output guard + monitor for the ticket pipeline ("LLM trích, code phán", IDEAS).

Log-only on purpose: nothing here blocks or changes an answer yet. It counts what each layer decided
(pre-LLM guard by kind, planner status, report status, text-to-SQL drafts) and scans report text with
the same banned-output patterns as the chat graph's finalize node. ``GET /api/v1/monitor/pipeline``
shows the counts to an Analyst. Counts live in process memory (reset on restart); a real deployment
would export them (Prometheus / OpenTelemetry) — TODO when Railway monitoring is chosen.
Alerts: ``src/services/alerts.py`` listens to every ``record`` (rules in ``catalog/alerts.yaml`` → Discord).
"""

import logging
import unicodedata
from collections import Counter
from collections.abc import Callable
from threading import Lock

from src.agents.guardrails import BANNED_OUTPUT_PATTERNS

logger = logging.getLogger("ai20k.monitor")


class PipelineMonitor:
    """Thread-safe counters keyed by (stage, outcome), e.g. ``("guard", "ask:money_m_unit")``."""

    def __init__(self) -> None:
        self._counts: Counter[tuple[str, str]] = Counter()
        self._lock = Lock()
        self._listener: Callable[[str, str], object] | None = None

    def set_listener(self, listener: Callable[[str, str], object] | None) -> None:
        """One listener (the alert engine) called after every ``record``; ``None`` detaches it."""
        self._listener = listener

    def record(self, stage: str, outcome: str) -> None:
        with self._lock:
            self._counts[(stage, outcome)] += 1
        listener = self._listener
        if listener is not None:
            try:
                listener(stage, outcome)
            except Exception:  # noqa: BLE001 — alerting must never break the request that was counted
                logger.exception("monitor listener failed stage=%s outcome=%s", stage, outcome)

    def snapshot(self) -> dict[str, dict[str, int]]:
        """Return ``{stage: {outcome: count}}``, e.g. ``{"planner": {"ready": 3, "unsupported": 1}}``."""
        with self._lock:
            result: dict[str, dict[str, int]] = {}
            for (stage, outcome), count in sorted(self._counts.items()):
                result.setdefault(stage, {})[outcome] = count
            return result

    def reset(self) -> None:
        with self._lock:
            self._counts.clear()


MONITOR = PipelineMonitor()


def inspect_output(text: str | None, *, source: str) -> list[str]:
    """Scan text about to reach a user; log + count violations, never raise (output guard, log-only).

    Returns:
        Violation types found, e.g. ``["system_prompt_leak"]``; ``[]`` when clean or empty.
    """
    if not text:
        return []
    normalized = unicodedata.normalize("NFC", text)
    found = [kind for kind, pattern in BANNED_OUTPUT_PATTERNS if pattern.search(normalized)]
    for kind in found:
        MONITOR.record("output_guard", f"{source}:{kind}")
        logger.warning("output_guard source=%s type=%s length=%d", source, kind, len(text))
    if not found:
        MONITOR.record("output_guard", f"{source}:clean")
    return found
