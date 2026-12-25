"""The trace sink: logs each event's formatted trace lines at INFO, tagged with their outcome.

Contract
--------
Public names:
- ``TRACE_LOGGER_NAME = "base_harness.trace"``: the logger this sink writes to, and the
  logger ``configured_logging`` gives a bare ``%(message)s`` console format.
- ``TraceOutcome = Literal["success", "failure", "warning"]`` and
  ``TRACE_OUTCOME_ATTRIBUTE = "trace_outcome"``: the log-record attribute that carries
  the outcome of a trace line's event.
- ``TraceLoggingSink(verbosity: TraceVerbosity)``: an ``EventSink`` (structurally).
  ``handle(event)`` logs every line of ``format_trace_lines(event, verbosity=...)`` at
  INFO on the trace logger, one plain-text record per line, in order.
  - Records of events with an outcome carry it as the ``trace_outcome`` extra:
    ``success`` (finished runs, tool results, accepted outputs, gate approvals),
    ``failure`` (failed runs, tool errors, failed model calls) or ``warning`` (gate
    rejections). Other records have no such extra.
  - The verbosity is fixed at construction.

Errors: none of its own; the dispatcher logs and isolates anything that raises.

Invariants: messages never contain ANSI codes: colour is a console concern, applied
only by the console formatter of ``configured_logging``. The sink holds only immutable
configuration and a logger, which is thread-safe, so the sink is thread-safe.

This module does NOT configure handlers or formatters (``logging_configuration.py``).
"""

import logging
from typing import Final, Literal

from base_harness.observability.events import (
    AgentRunFinished,
    GateVerdictIssued,
    HarnessEvent,
    ModelCallFailed,
    StructuredOutputAccepted,
    ToolCallCompleted,
)
from base_harness.observability.trace_formatting import format_trace_lines
from base_harness.types import TraceVerbosity

TRACE_LOGGER_NAME: Final = "base_harness.trace"
TRACE_OUTCOME_ATTRIBUTE: Final = "trace_outcome"

type TraceOutcome = Literal["success", "failure", "warning"]

# ---- Sink ----


class TraceLoggingSink:
    """Logs readable trace lines for each event at INFO on the trace logger."""

    def __init__(self, verbosity: TraceVerbosity) -> None:
        self._logger = logging.getLogger(TRACE_LOGGER_NAME)
        self._verbosity = verbosity

    def handle(self, event: HarnessEvent) -> None:
        """Log the event's trace lines, one record per line."""
        lines = format_trace_lines(event, verbosity=self._verbosity)

        outcome = _outcome_of(event)
        extra = None if outcome is None else {TRACE_OUTCOME_ATTRIBUTE: outcome}

        for line in lines:
            self._logger.info("%s", line, extra=extra)


# ---- Outcomes ----


def _outcome_of(event: HarnessEvent) -> TraceOutcome | None:
    """The outcome of the event's lines, or ``None`` for neutral lines."""
    match event:
        case AgentRunFinished():
            return "success" if event.outcome == "succeeded" else "failure"
        case ToolCallCompleted():
            return "success" if event.succeeded else "failure"
        case GateVerdictIssued():
            return "success" if event.approved else "warning"
        case StructuredOutputAccepted():
            return "success"
        case ModelCallFailed():
            return "failure"
        case _:
            return None
