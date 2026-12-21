"""Per-node tracing (OpenTelemetry + OpenInference conventions) to debug a request step by step.

Off by default (``TRACING_ENABLED`` in ``catalog/flags.yaml``). When off, nothing is configured and the
OpenTelemetry API hands out a no-op tracer: ``node`` / ``traced`` cost one context switch and never
serialize anything. When on, ``setup_tracing`` sends spans over OTLP/HTTP to Phoenix (local UI at
http://localhost:6006) and auto-instruments LangChain, so every LLM call shows its messages, raw output,
tokens and model. Code steps (guards, validators, decisions) are wrapped here with ``node`` / ``traced``
and carry ``input.value`` / ``output.value`` like the LLM spans, so the UI shows one tree per ticket:

    planner.analyze_ticket
    ├─ planner.normalize          "roas bao cao google…" → "ROAS báo cáo Google…"
    ├─ planner.input_guards       → pass
    ├─ ChatOpenAI                 messages → raw JSON          (auto, LangChain instrumentor)
    ├─ planner.decode             raw JSON → decided analysis
    │  └─ planner.validate_channel_scope   (question, channels, excluded) → False
    └─ …

Same spans work with Langfuse: point ``TRACING_ENDPOINT`` at its OTLP endpoint; no code change.
"""

from __future__ import annotations

import functools
import inspect
import json
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Span, Status, StatusCode, TracerProvider

from src.flags import flag

logger = logging.getLogger("ai20k.tracing")
_MAX_VALUE_CHARS = 20_000  # một span quá to làm UI chậm; prompt hệ thống đã nằm ở span LLM
_provider: TracerProvider | None = None  # None = tắt (tracer no-op)

# OpenInference span kinds Phoenix / Langfuse hiểu (icon + bộ lọc trên UI).
CHAIN = "CHAIN"
GUARDRAIL = "GUARDRAIL"
LLM = "LLM"


def setup_tracing(project: str | None = None) -> bool:
    """Configure the exporter + LangChain auto-instrumentation once, when ``TRACING_ENABLED`` is on.

    Args:
        project: Project name on the trace UI; defaults to the ``tracing_project`` flag.

    Returns:
        Whether tracing is active after the call.
    """
    global _provider
    if _provider is not None:
        return True
    if not flag("tracing"):
        return False
    # Import trễ: gói exporter / instrumentor chỉ cần khi bật cờ.
    from openinference.instrumentation.langchain import LangChainInstrumentor
    from phoenix.otel import register

    provider = register(
        project_name=project or flag("tracing_project"),
        endpoint=flag("tracing_endpoint"),
        headers=parse_headers(flag("tracing_headers")),
        batch=True,
        auto_instrument=False,
        set_global_tracer_provider=True,
        verbose=False,
    )
    LangChainInstrumentor().instrument(tracer_provider=provider)
    _provider = provider
    logger.info("tracing_enabled endpoint=%s project=%s", flag("tracing_endpoint"), project or flag("tracing_project"))
    return True


def parse_headers(raw: str) -> dict[str, str] | None:
    """Parse ``k=v,k2=v2`` (flag ``tracing_headers``) into a dict; empty → None.

    Raises:
        ValueError: A part has no ``=`` or an empty key (fail loud, not a silently dropped header).
    """
    if not raw or not raw.strip():
        return None
    headers = {}
    for part in raw.split(","):
        key, sep, value = part.partition("=")
        if not sep or not key.strip():
            raise ValueError(f"TRACING_HEADERS sai dạng k=v: {part!r}")
        headers[key.strip()] = value.strip()
    return headers


def use_provider(provider: TracerProvider | None) -> None:
    """Route ``node`` / ``traced`` spans to ``provider`` (tests: in-memory exporter); None turns tracing off."""
    global _provider
    _provider = provider


def enabled() -> bool:
    """Whether spans are being recorded (lets callers skip building expensive inputs)."""
    return _provider is not None


def shutdown_tracing() -> None:
    """Flush pending spans (call before a short-lived script exits)."""
    if _provider is not None and hasattr(_provider, "force_flush"):
        _provider.force_flush()


def _tracer() -> trace.Tracer:
    return _provider.get_tracer("meshquery") if _provider is not None else trace.NoOpTracer()


def to_trace_value(value: Any) -> str:
    """Serialize a value for ``input.value`` / ``output.value``: pydantic → JSON, str as is, else JSON."""
    if isinstance(value, str):
        text = value
    elif hasattr(value, "model_dump"):
        text = json.dumps(value.model_dump(mode="json", exclude_none=True), ensure_ascii=False)
    else:
        text = json.dumps(value, ensure_ascii=False, default=_fallback)
    return text if len(text) <= _MAX_VALUE_CHARS else f"{text[:_MAX_VALUE_CHARS]}…(+{len(text) - _MAX_VALUE_CHARS})"


def _fallback(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json", exclude_none=True)
    if isinstance(value, set | frozenset):
        return sorted(value, key=str)
    return str(value)


def _set_io(span: Span, key: str, value: Any) -> None:
    text = to_trace_value(value)
    span.set_attribute(f"{key}.value", text)
    span.set_attribute(f"{key}.mime_type", "text/plain" if isinstance(value, str) else "application/json")


class NodeSpan:
    """Handle yielded by ``node``: record the output and extra attributes of the step."""

    def __init__(self, span: Span) -> None:
        self._span = span

    @property
    def recording(self) -> bool:
        return self._span.is_recording()

    def output(self, value: Any) -> None:
        if self._span.is_recording():
            _set_io(self._span, "output", value)

    def attr(self, key: str, value: str | int | float | bool) -> None:
        if self._span.is_recording():
            self._span.set_attribute(key, value)

    def event(self, name: str, **attributes: str | int | float | bool) -> None:
        if self._span.is_recording():
            self._span.add_event(name, attributes)


def current_step() -> NodeSpan:
    """The innermost open step (no-op handle when tracing is off), to add events from nested code."""
    return NodeSpan(trace.get_current_span())


@contextmanager
def node(name: str, *, kind: str = CHAIN, input: Any = None) -> Iterator[NodeSpan]:  # noqa: A002
    """Open a span for one pipeline step; exceptions are recorded and re-raised.

    Example::

        with node("planner.input_guards", kind=GUARDRAIL, input=question) as step:
            issue = run_pre_llm_guards(question)
            step.output(issue or "pass")
    """
    with _tracer().start_as_current_span(name, record_exception=True, set_status_on_exception=True) as span:
        if span.is_recording():
            span.set_attribute("openinference.span.kind", kind)
            if input is not None:
                _set_io(span, "input", input)
        yield NodeSpan(span)
        if span.is_recording():
            span.set_status(Status(StatusCode.OK))


def traced(
    name: str,
    *,
    kind: str = CHAIN,
    inputs: Callable[..., Any] | None = None,
    output: Callable[[Any], Any] | None = None,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator form of ``node`` for sync and async functions.

    Args:
        name: Span name.
        kind: OpenInference span kind.
        inputs: Builds the input value from the call's arguments; default = bound arguments.
        output: Builds the output value from the return value; default = the return value.
    """

    def decorate(func: Callable[..., Any]) -> Callable[..., Any]:
        signature = inspect.signature(func)

        def _input(args: tuple, kwargs: dict) -> Any:
            if _provider is None:
                return None  # tắt: không tốn công serialize
            if inputs is not None:
                return inputs(*args, **kwargs)
            bound = signature.bind_partial(*args, **kwargs)
            return dict(bound.arguments)

        def _output(step: NodeSpan, result: Any) -> None:
            if step.recording:
                step.output(output(result) if output is not None else result)

        if inspect.iscoroutinefunction(func):

            @functools.wraps(func)
            async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
                with node(name, kind=kind, input=_input(args, kwargs)) as step:
                    result = await func(*args, **kwargs)
                    _output(step, result)
                    return result

            return async_wrapper

        @functools.wraps(func)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            with node(name, kind=kind, input=_input(args, kwargs)) as step:
                result = func(*args, **kwargs)
                _output(step, result)
                return result

        return wrapper

    return decorate
