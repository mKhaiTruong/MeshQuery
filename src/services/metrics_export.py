"""What the app counts, as Prometheus text: ``GET /metrics`` (layer 6), open only when flag ``metrics_token`` is set.

The counters live in this process and start at 0 after a restart, which is what Prometheus expects of a counter:
``rate()`` / ``increase()`` handle the reset, and several instances are scraped one by one and summed by the query.
The daily $ and call count come from Postgres when ``TICKET_DB_URL`` is set, so every instance reports the same number:
read them with ``max``, not ``sum``.

    scrape_configs:
      - job_name: meshquery
        scheme: https
        authorization: {credentials: <METRICS_TOKEN>}
        static_configs: [{targets: ["<host>"]}]

Labels only carry names from the code (stage, outcome, route template, status): never a question, a user or a ticket id.
"""

from __future__ import annotations

import logging
import threading
import time
from bisect import bisect_left
from collections.abc import Awaitable, Callable, Iterable, Mapping, MutableMapping
from typing import Any

from src.services.llm import llm_budget
from src.services.llm_cost import DAILY_SPEND
from src.services.pipeline_monitor import MONITOR

logger = logging.getLogger("ai20k.monitor")

CONTENT_TYPE = "text/plain; version=0.0.4; charset=utf-8"
# Seconds. Reads answer in milliseconds, a question that asks the LLM in 1-10 s (p95 about 9 s).
BUCKETS = (0.01, 0.05, 0.1, 0.5, 1.0, 2.5, 5.0, 10.0, 20.0, 60.0)
_STARTED = time.time()

Message = MutableMapping[str, Any]


class RequestTimes:
    """Thread-safe histogram of request durations per (method, route template, status)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._series: dict[tuple[str, str, str], tuple[list[int], list[float]]] = {}

    def observe(self, method: str, route: str, status: str, seconds: float) -> None:
        with self._lock:
            hits, total = self._series.setdefault((method, route, status), ([0] * (len(BUCKETS) + 1), [0.0]))
            hits[bisect_left(BUCKETS, seconds)] += 1
            total[0] += seconds

    def lines(self, name: str) -> Iterable[str]:
        with self._lock:
            series = {key: (list(hits), total[0]) for key, (hits, total) in sorted(self._series.items())}
        for (method, route, status), (hits, total) in series.items():
            labels = {"method": method, "route": route, "status": status}
            running = 0
            for edge, count in zip([*map(str, BUCKETS), "+Inf"], hits, strict=True):
                running += count
                yield _line(f"{name}_bucket", running, {**labels, "le": edge})
            yield _line(f"{name}_sum", total, labels)
            yield _line(f"{name}_count", running, labels)

    def reset(self) -> None:
        with self._lock:
            self._series.clear()


REQUEST_TIMES = RequestTimes()


class RequestTimer:
    """ASGI middleware that feeds ``REQUEST_TIMES``; the answer itself passes through untouched."""

    def __init__(self, app: Callable[..., Awaitable[None]], times: RequestTimes = REQUEST_TIMES) -> None:
        self.app = app
        self.times = times

    async def __call__(self, scope: Message, receive: Callable[..., Any], send: Callable[..., Any]) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status = "500"  # an exception that no handler turned into an answer

        async def watch(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = str(message["status"])
            await send(message)

        started = time.perf_counter()
        try:
            await self.app(scope, receive, watch)
        finally:
            route = _template(scope)
            method = scope["method"] if route != "unmatched" else "any"
            self.times.observe(method, route, status, time.perf_counter() - started)


def _template(scope: Message) -> str:
    """"/api/v1/tickets/{ticket_id}", never the raw path: one series per route, no ids; "unmatched" for a 404 path."""
    template = getattr(scope.get("route"), "path_format", None)
    if not template:
        return "unmatched"
    # FastAPI may leave out the prefix of the router ("/api/v1"); it is what stands before the filled-in template.
    filled = template.format(**scope.get("path_params", {}))
    return scope["path"].removesuffix(filled) + template if scope["path"].endswith(filled) else template


def _escape(value: str) -> str:
    return value.replace("\\", r"\\").replace("\n", r"\n").replace('"', r"\"")


def _line(name: str, value: float, labels: Mapping[str, str] | None = None) -> str:
    text = ",".join(f'{key}="{_escape(label)}"' for key, label in (labels or {}).items())
    return f"{name}{{{text}}} {value!r}" if text else f"{name} {value!r}"


def _today() -> list[tuple[str, str, float]]:
    try:
        return [
            ("meshquery_llm_spend_usd_today", "Chat LLM spend of the Vietnam day in USD.", float(DAILY_SPEND.usd)),
            ("meshquery_llm_calls_today", "LLM calls counted against LLM_DAILY_CAP today.", llm_budget.used),
        ]
    except Exception:  # noqa: BLE001 — a dead database must not hide the counters that explain why
        logger.exception("metrics_store_failed")
        return []


def render() -> str:
    """Every metric in Prometheus text format 0.0.4."""
    events = "meshquery_events_total"
    seconds = "meshquery_http_request_duration_seconds"
    lines = [f"# HELP {events} What each pipeline layer decided (GET /api/v1/monitor/pipeline).", f"# TYPE {events} counter"]
    lines += [
        _line(events, count, {"stage": stage, "outcome": outcome})
        for stage, outcomes in MONITOR.snapshot().items() for outcome, count in outcomes.items()
    ]
    lines += [f"# HELP {seconds} Time to answer an HTTP request.", f"# TYPE {seconds} histogram", *REQUEST_TIMES.lines(seconds)]
    gauges = [
        *_today(),
        ("meshquery_llm_calls_cap", "LLM_DAILY_CAP.", llm_budget.cap),
        ("process_start_time_seconds", "Start time of this process since the Unix epoch.", _STARTED),
    ]
    for name, what, value in gauges:
        lines += [f"# HELP {name} {what}", f"# TYPE {name} gauge", _line(name, value)]
    return "\n".join(lines) + "\n"
