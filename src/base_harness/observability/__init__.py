"""Observability: typed events, the dispatcher, trace logs, metrics, JSONL and logging.

Contract
--------
Flow: emitters build frozen events, then ``EventDispatcher.emit`` passes each one to
every sink: ``TraceLoggingSink``, ``MetricsSink`` (feeding ``MetricsRegistry``) and
``JsonlEventSink``. The composition root builds the dispatcher and its sinks itself.

This package re-exports exactly, from its modules:
- ``event_scope.py``: ``EventScope``.
- ``events.py``: ``HarnessEvent``, ``event_name`` and the ten event types (defined in
  ``agent_events.py`` and ``call_events.py``).
- ``event_dispatcher.py``: ``EventSink`` (Protocol) and ``EventDispatcher``.
- ``trace_sink.py``: ``TraceLoggingSink``, ``TRACE_LOGGER_NAME``,
  ``TRACE_OUTCOME_ATTRIBUTE`` and ``TraceOutcome``.
- ``metrics_registry.py``: ``MetricsRegistry``; ``metrics_sink.py``: ``MetricsSink``;
  ``metrics_snapshot.py``: ``MetricsSnapshot``, ``ModelMetrics``, ``AgentMetrics``,
  ``ToolMetrics`` and ``OutputMetrics``.
- ``jsonl_event_sink.py``: ``JsonlEventSink``.
- ``logging_configuration.py``: ``LoggingSettings`` and ``configured_logging``.
- ``observability_settings.py``: ``ObservabilitySettings``.
Internal, not re-exported: ``trace_wording.py``, ``trace_formatting.py`` and
``metrics_accumulator.py``.

Layering: layer 2. It imports only ``errors``, ``types``, ``config`` and the standard
library (plus ``pydantic``).

This package does NOT know prices (each ``ModelCallCompleted`` carries its cost) and
never persists metrics: they are in-process only.
"""

from base_harness.observability.event_dispatcher import EventDispatcher, EventSink
from base_harness.observability.event_scope import EventScope
from base_harness.observability.events import (
    AgentRunFinished,
    AgentRunStarted,
    GateVerdictIssued,
    HarnessEvent,
    ModelCallCompleted,
    ModelCallFailed,
    ModelCallStarted,
    StructuredOutputAccepted,
    StructuredOutputRejected,
    ToolCallCompleted,
    ToolCallStarted,
    event_name,
)
from base_harness.observability.jsonl_event_sink import JsonlEventSink
from base_harness.observability.logging_configuration import LoggingSettings, configured_logging
from base_harness.observability.metrics_registry import MetricsRegistry
from base_harness.observability.metrics_sink import MetricsSink
from base_harness.observability.metrics_snapshot import (
    AgentMetrics,
    MetricsSnapshot,
    ModelMetrics,
    OutputMetrics,
    ToolMetrics,
)
from base_harness.observability.observability_settings import ObservabilitySettings
from base_harness.observability.trace_sink import (
    TRACE_LOGGER_NAME,
    TRACE_OUTCOME_ATTRIBUTE,
    TraceLoggingSink,
    TraceOutcome,
)

__all__ = [
    "TRACE_LOGGER_NAME",
    "TRACE_OUTCOME_ATTRIBUTE",
    "AgentMetrics",
    "AgentRunFinished",
    "AgentRunStarted",
    "EventDispatcher",
    "EventScope",
    "EventSink",
    "GateVerdictIssued",
    "HarnessEvent",
    "JsonlEventSink",
    "LoggingSettings",
    "MetricsRegistry",
    "MetricsSink",
    "MetricsSnapshot",
    "ModelCallCompleted",
    "ModelCallFailed",
    "ModelCallStarted",
    "ModelMetrics",
    "ObservabilitySettings",
    "OutputMetrics",
    "StructuredOutputAccepted",
    "StructuredOutputRejected",
    "ToolCallCompleted",
    "ToolCallStarted",
    "ToolMetrics",
    "TraceLoggingSink",
    "TraceOutcome",
    "configured_logging",
    "event_name",
]
