"""Layer 6 alerts: ``pipeline_monitor`` counts → rules in ``catalog/alerts.yaml`` → Discord webhook.

Wiring: ``install()`` (app startup) registers ``AlertEngine.observe`` as a listener of ``MONITOR``. Every
``MONITOR.record(stage, outcome)`` is matched against the rules; a rule fires when ``threshold`` matches fall
inside its sliding ``window_s``, then stays quiet for ``cooldown_s``. A fire is always logged and counted
(``MONITOR`` stage ``alert``, so ``GET /api/v1/monitor/pipeline`` shows it); it is posted to Discord only when
flag ``alert_discord_webhook`` is set. Posting runs on one daemon thread with a bounded queue: a slow or dead
webhook never delays a request, and a flood drops alerts instead of growing memory.
"""

import logging
import queue
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path

import httpx
import yaml

from src.flags import flag
from src.services.pipeline_monitor import MONITOR, PipelineMonitor

logger = logging.getLogger("ai20k.alerts")
ALERTS_PATH = Path(__file__).resolve().parents[2] / "catalog" / "alerts.yaml"
ALERT_STAGE = "alert"  # fires are recorded under this stage; rules never watch it (no feedback loop)
_DISCORD_LIMIT = 1900  # Discord rejects content > 2000 chars
_REQUIRED = {"stage", "outcome", "threshold", "window_s", "cooldown_s", "message"}


class AlertConfigError(ValueError):
    """Malformed ``catalog/alerts.yaml`` entry."""


@dataclass(frozen=True)
class AlertRule:
    """One rule from ``catalog/alerts.yaml``."""

    name: str
    stage: str
    outcome: str
    threshold: int
    window_s: float
    cooldown_s: float
    message: str
    exclude: str = ""
    # Luật theo tỉ lệ: chỉ bắn khi trong cửa sổ có ít nhất ``min_events`` sự kiện của ``stage`` VÀ
    # số lần khớp / tổng sự kiện của stage ≥ ``rate`` (vd ≥ 50% ticket unsupported trong 30 phút).
    rate: float | None = None
    min_events: int = 0

    def matches(self, stage: str, outcome: str) -> bool:
        if stage != self.stage:
            return False
        if self.exclude and any(fnmatchcase(outcome, p) for p in self.exclude.split("|")):
            return False
        return any(fnmatchcase(outcome, p) for p in self.outcome.split("|"))


@dataclass(frozen=True)
class Alert:
    """A fired rule: what to tell the on-call person."""

    rule: str
    stage: str
    outcome: str
    count: int
    window_s: float
    message: str

    def text(self) -> str:
        return (
            f"🚨 **{self.rule}** — {self.count} lần `{self.stage}:{self.outcome}` trong {self.window_s:g}s\n"
            f"{self.message}"
        )[:_DISCORD_LIMIT]


def parse_rules(data: dict) -> tuple[AlertRule, ...]:
    """Validate the YAML mapping into rules; raises ``AlertConfigError`` on the first bad entry."""
    rules = []
    for name, entry in (data or {}).items():
        if not isinstance(entry, dict):
            raise AlertConfigError(f"alerts.yaml: {name} must be a mapping")
        missing = _REQUIRED - set(entry)
        unknown = set(entry) - _REQUIRED - {"exclude", "rate", "min_events"}
        if missing or unknown:
            raise AlertConfigError(f"alerts.yaml: {name} missing {sorted(missing)} / unknown {sorted(unknown)}")
        rule = AlertRule(name=name, **entry)
        if rule.stage == ALERT_STAGE:
            raise AlertConfigError(f"alerts.yaml: {name} cannot watch stage {ALERT_STAGE!r}")
        if not (isinstance(rule.threshold, int) and rule.threshold >= 1) or rule.window_s <= 0 or rule.cooldown_s < 0:
            raise AlertConfigError(f"alerts.yaml: {name} needs threshold >= 1, window_s > 0, cooldown_s >= 0")
        if rule.rate is not None and not (0 < rule.rate <= 1 and isinstance(rule.min_events, int) and rule.min_events >= 1):
            raise AlertConfigError(f"alerts.yaml: {name} needs 0 < rate <= 1 and min_events >= 1")
        rules.append(rule)
    return tuple(rules)


@cache
def load_rules(path: Path = ALERTS_PATH) -> tuple[AlertRule, ...]:
    return parse_rules(yaml.safe_load(path.read_text(encoding="utf-8")))


@dataclass
class AlertEngine:
    """Sliding-window counter per rule. ``observe`` is a ``PipelineMonitor`` listener."""

    rules: tuple[AlertRule, ...]
    notify: Callable[[Alert], None]
    clock: Callable[[], float] = time.monotonic
    _hits: dict[str, deque[float]] = field(default_factory=dict)
    _seen: dict[str, deque[float]] = field(default_factory=dict)  # mọi sự kiện của stage (mẫu số luật tỉ lệ)
    _quiet_until: dict[str, float] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def observe(self, stage: str, outcome: str) -> list[Alert]:
        if stage == ALERT_STAGE:
            return []
        now = self.clock()
        fired = []
        with self._lock:
            for rule in self.rules:
                seen = None
                if rule.rate is not None and stage == rule.stage:
                    seen = self._seen.setdefault(rule.name, deque())
                    seen.append(now)
                    while seen and seen[0] <= now - rule.window_s:
                        seen.popleft()
                if not rule.matches(stage, outcome):
                    continue
                hits = self._hits.setdefault(rule.name, deque())
                hits.append(now)
                while hits and hits[0] <= now - rule.window_s:
                    hits.popleft()
                rate_ok = seen is None or (len(seen) >= rule.min_events and len(hits) / len(seen) >= rule.rate)
                if len(hits) >= rule.threshold and rate_ok and now >= self._quiet_until.get(rule.name, float("-inf")):
                    fired.append(Alert(rule.name, stage, outcome, len(hits), rule.window_s, rule.message))
                    self._quiet_until[rule.name] = now + rule.cooldown_s
                    hits.clear()
                    if seen is not None:
                        seen.clear()
        for alert in fired:
            self.notify(alert)
        return fired


class DiscordSender:
    """Posts alerts to the webhook in flag ``alert_discord_webhook`` from one background thread."""

    def __init__(self, post: Callable[[str, dict], None] | None = None, maxsize: int = 100) -> None:
        self._post = post or _http_post
        self._queue: queue.Queue[tuple[str, dict]] = queue.Queue(maxsize=maxsize)
        self._thread: threading.Thread | None = None
        self._start_lock = threading.Lock()

    def __call__(self, alert: Alert) -> None:
        logger.warning("alert rule=%s stage=%s outcome=%s count=%d", alert.rule, alert.stage, alert.outcome, alert.count)
        MONITOR.record(ALERT_STAGE, alert.rule)
        url = str(flag("alert_discord_webhook"))
        if not url:
            return
        # allowed_mentions rỗng: nội dung (có thể chứa outcome lạ) không bao giờ ping @everyone / @here.
        payload = {"content": alert.text(), "username": "MeshQuery monitor", "allowed_mentions": {"parse": []}}
        try:
            self._queue.put_nowait((url, payload))
        except queue.Full:
            logger.error("alert dropped (queue full) rule=%s", alert.rule)
            return
        self._ensure_thread()

    def _ensure_thread(self) -> None:
        with self._start_lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="alert-sender", daemon=True)
                self._thread.start()

    def _run(self) -> None:
        while True:
            url, payload = self._queue.get()
            try:
                self._post(url, payload)
            except Exception as exc:  # noqa: BLE001 — a broken webhook must never take the app down
                logger.error("alert post failed type=%s", type(exc).__name__)  # no URL: it is a secret
            finally:
                self._queue.task_done()

    def drain(self, timeout: float = 5.0) -> None:
        """Block until queued alerts are posted (tests / graceful shutdown)."""
        deadline = time.monotonic() + timeout
        while self._queue.unfinished_tasks and time.monotonic() < deadline:
            time.sleep(0.01)


def _http_post(url: str, payload: dict) -> None:
    httpx.post(url, json=payload, timeout=5.0).raise_for_status()


def install(monitor: PipelineMonitor = MONITOR, sender: Callable[[Alert], None] | None = None) -> AlertEngine:
    """Attach an engine with the catalog rules to ``monitor`` (idempotent per monitor). Called at app startup."""
    engine = AlertEngine(rules=load_rules(), notify=sender or DiscordSender())
    monitor.set_listener(engine.observe)
    return engine
