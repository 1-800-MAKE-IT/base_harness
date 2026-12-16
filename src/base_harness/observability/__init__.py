"""Observability: event scope, typed events, dispatcher, trace logs, metrics, JSONL and logging.

Contract
--------
This package re-exports, from its modules:
- ``event_scope.py``: ``EventScope`` (thread, run, agent path, invocation path).
- ``events.py``: the fifteen frozen event types, the ``HarnessEvent`` union and
  ``event_name`` (the types themselves live in ``agent_events.py`` and
  ``call_events.py``).
- ``text_preview.py``: ``preview_text`` and ``preview_mapping``.
- ``event_dispatcher.py``: ``EventSink`` (Protocol) and ``EventDispatcher``.
- ``trace_formatting.py``: ``format_trace_lines``.
- ``trace_settings.py``: ``ObservabilitySettings`` and ``TraceVerbosity`` (re-exported
  from ``base_harness.types``).
- ``trace_sink.py``: ``TraceLoggingSink``, ``TRACE_LOGGER_NAME``, ``TraceOutcome`` and
  ``TRACE_OUTCOME_ATTRIBUTE``.
- ``metrics_registry.py``: ``MetricsRegistry``; ``metrics_snapshot.py``:
  ``MetricsSnapshot``, ``ModelMetrics``, ``AgentMetrics``, ``ToolMetrics`` and
  ``OutputMetrics``; ``metrics_sink.py``: ``MetricsSink``.
- ``jsonl_event_sink.py``: ``JsonlEventSink``.
- ``logging_configuration.py``: ``LoggingSettings`` and ``configure_logging``.
- ``dispatcher_factory.py``: ``Closeable`` and ``build_event_dispatcher``.
Internal modules, not re-exported: ``trace_line.py``, ``trace_line_descriptions.py``,
``trace_call_lines.py``, ``metrics_accumulator.py`` and ``log_formatters.py``.

Layering: layer 2. It imports only ``errors``, ``types`` and ``config`` from the
library; ``runtime`` imports ``EventScope`` from here, never the reverse.

This package does NOT know prices (they belong to the provider) and never persists
metrics: they are in-process only.
"""

from base_harness.observability.dispatcher_factory import Closeable, build_event_dispatcher
from base_harness.observability.event_dispatcher import EventDispatcher, EventSink
from base_harness.observability.event_scope import EventScope
from base_harness.observability.events import (
    AgentRunFinished,
    AgentRunStarted,
    GateVerdictIssued,
    HarnessEvent,
    ModelCallCompleted,
    ModelCallFailed,
    ModelCallRetried,
    ModelCallStarted,
    ModelRefusalFallbackUsed,
    StructuredOutputAccepted,
    StructuredOutputMissing,
    StructuredOutputRejected,
    SubagentDelegationFinished,
    SubagentDelegationStarted,
    ToolCallCompleted,
    ToolCallStarted,
    event_name,
)
from base_harness.observability.jsonl_event_sink import JsonlEventSink
from base_harness.observability.logging_configuration import LoggingSettings, configure_logging
from base_harness.observability.metrics_registry import MetricsRegistry
from base_harness.observability.metrics_sink import MetricsSink
from base_harness.observability.metrics_snapshot import (
    AgentMetrics,
    MetricsSnapshot,
    ModelMetrics,
    OutputMetrics,
    ToolMetrics,
)
from base_harness.observability.text_preview import preview_mapping, preview_text
from base_harness.observability.trace_formatting import format_trace_lines
from base_harness.observability.trace_settings import ObservabilitySettings, TraceVerbosity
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
    "Closeable",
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
    "ModelCallRetried",
    "ModelCallStarted",
    "ModelMetrics",
    "ModelRefusalFallbackUsed",
    "ObservabilitySettings",
    "OutputMetrics",
    "StructuredOutputAccepted",
    "StructuredOutputMissing",
    "StructuredOutputRejected",
    "SubagentDelegationFinished",
    "SubagentDelegationStarted",
    "ToolCallCompleted",
    "ToolCallStarted",
    "ToolMetrics",
    "TraceLoggingSink",
    "TraceOutcome",
    "TraceVerbosity",
    "build_event_dispatcher",
    "configure_logging",
    "event_name",
    "format_trace_lines",
    "preview_mapping",
    "preview_text",
]
