"""The trace sink: logs each event's formatted trace lines at INFO, optionally coloured.

Contract
--------
Public names:
- ``TRACE_LOGGER_NAME = "base_harness.trace"``: the logger the composition root gives
  this sink, and the logger ``configure_logging`` gives a bare ``%(message)s`` format.
- ``TraceLoggingSink(logger, verbosity, max_preview_characters, use_colour)``: an
  ``EventSink`` (structurally). ``handle(event)`` logs every line of
  ``format_trace_lines(event, verbosity=..., max_preview_characters=...)`` at INFO on
  ``logger``, one log record per line, in order.
  - With ``use_colour``, the lines of a success are green (finished runs, tool results,
    finished delegations, accepted outputs, gate approvals), of a failure red (failed
    runs, tool errors, failed model calls, failed delegations) and of a gate rejection
    yellow; other lines stay plain. Without it, lines carry no ANSI codes.
  - The verbosity is fixed at construction.

Errors: those of ``format_trace_lines`` (the dispatcher logs and isolates them).

Invariants: the sink holds only immutable configuration and a logger, which is
thread-safe, so the sink is thread-safe.

This module does NOT configure handlers or formatters (``logging_configuration.py``).
"""

import logging

from base_harness.observability.events import (
    AgentRunFinished,
    GateVerdictIssued,
    HarnessEvent,
    ModelCallFailed,
    StructuredOutputAccepted,
    SubagentDelegationFinished,
    ToolCallCompleted,
)
from base_harness.observability.trace_formatting import format_trace_lines
from base_harness.types import TraceVerbosity

TRACE_LOGGER_NAME = "base_harness.trace"

_GREEN = "\x1b[32m"
_RED = "\x1b[31m"
_YELLOW = "\x1b[33m"
_RESET = "\x1b[0m"

# ---- Sink ----


class TraceLoggingSink:
    """Logs readable trace lines for each event at INFO."""

    def __init__(
        self,
        logger: logging.Logger,
        verbosity: TraceVerbosity,
        max_preview_characters: int,
        use_colour: bool,
    ) -> None:
        self._logger = logger
        self._verbosity = verbosity
        self._max_preview_characters = max_preview_characters
        self._use_colour = use_colour

    def handle(self, event: HarnessEvent) -> None:
        """Log the event's trace lines, one record per line."""
        lines = format_trace_lines(
            event,
            verbosity=self._verbosity,
            max_preview_characters=self._max_preview_characters,
        )

        colour = _colour_of(event) if self._use_colour else None

        for line in lines:
            if colour is None:
                self._logger.info("%s", line)
            else:
                self._logger.info("%s%s%s", colour, line, _RESET)


# ---- Colours ----


def _colour_of(event: HarnessEvent) -> str | None:
    """The ANSI colour for the event's lines, or ``None`` for plain lines."""
    match event:
        case AgentRunFinished():
            return _GREEN if event.outcome == "succeeded" else _RED
        case ToolCallCompleted() | SubagentDelegationFinished():
            return _GREEN if event.succeeded else _RED
        case GateVerdictIssued():
            return _GREEN if event.approved else _YELLOW
        case StructuredOutputAccepted():
            return _GREEN
        case ModelCallFailed():
            return _RED
        case _:
            return None
