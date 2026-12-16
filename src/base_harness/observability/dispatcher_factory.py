"""Builds the event dispatcher and its sinks from ``ObservabilitySettings``.

Contract
--------
Public names:
- ``Closeable`` (``Protocol``): ``close() -> None``; what the composition root closes.
- ``build_event_dispatcher(settings: ObservabilitySettings, *, metrics_registry:
  MetricsRegistry) -> tuple[EventDispatcher, tuple[Closeable, ...]]``. The dispatcher
  gets ``settings.max_preview_characters`` (for ``EventDispatcher.preview``) and these
  sinks, in order:
  1. a ``MetricsSink`` over ``metrics_registry``, always: metrics are always collected,
     because ``AgentResult.usage`` reads them;
  2. a ``TraceLoggingSink`` on the ``base_harness.trace`` logger with the settings'
     verbosity and preview length (``silent`` verbosity logs nothing; colour belongs to
     ``LoggingSettings``);
  3. a ``JsonlEventSink`` when ``jsonl_event_path`` is set.
  The closeables are the sinks that hold resources: the JSONL sink when present, else
  none. The composition root closes them when it shuts down.

Errors: ``ConfigurationError`` from ``JsonlEventSink`` when the JSONL file cannot be
opened.

Invariants: the registry is injected, never built here, so the caller and every agent
read the same metrics (the composition root builds it with
``MetricsRegistry(maximum_tracked_runs=settings.maximum_tracked_runs)``).

This module does NOT configure logging handlers (``configure_logging`` does) and holds
no state.
"""

import logging
from typing import Protocol

from base_harness.observability.event_dispatcher import EventDispatcher, EventSink
from base_harness.observability.jsonl_event_sink import JsonlEventSink
from base_harness.observability.metrics_registry import MetricsRegistry
from base_harness.observability.metrics_sink import MetricsSink
from base_harness.observability.trace_settings import ObservabilitySettings
from base_harness.observability.trace_sink import TRACE_LOGGER_NAME, TraceLoggingSink

# ---- Closeable protocol ----


class Closeable(Protocol):
    """A resource that the composition root closes at shutdown."""

    def close(self) -> None:
        """Release the resource; calling it twice is harmless."""
        ...


# ---- Factory ----


def build_event_dispatcher(
    settings: ObservabilitySettings,
    *,
    metrics_registry: MetricsRegistry,
) -> tuple[EventDispatcher, tuple[Closeable, ...]]:
    """Wire the metrics, trace and (optional) JSONL sinks into one dispatcher.

    Raises:
        ConfigurationError: The JSONL event file cannot be opened.
    """
    trace_sink = TraceLoggingSink(
        logging.getLogger(TRACE_LOGGER_NAME),
        settings.trace_verbosity,
        settings.max_preview_characters,
    )

    sinks: list[EventSink] = [MetricsSink(metrics_registry), trace_sink]
    closeables: list[Closeable] = []

    if settings.jsonl_event_path is not None:
        jsonl_sink = JsonlEventSink(settings.jsonl_event_path)
        sinks.append(jsonl_sink)
        closeables.append(jsonl_sink)

    dispatcher = EventDispatcher(sinks, max_preview_characters=settings.max_preview_characters)

    return dispatcher, tuple(closeables)
