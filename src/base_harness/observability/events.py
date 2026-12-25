"""The ``HarnessEvent`` union of the ten event types and their JSONL names.

Contract
--------
Public names:
- Every event type, re-exported from ``agent_events.py`` (``AgentRunStarted``,
  ``AgentRunFinished``, ``StructuredOutputRejected``, ``StructuredOutputAccepted`` and
  ``GateVerdictIssued``) and ``call_events.py`` (``ModelCallStarted``,
  ``ModelCallCompleted``, ``ModelCallFailed``, ``ToolCallStarted`` and
  ``ToolCallCompleted``). This module is where callers import them from.
- ``HarnessEvent``: the union of those ten frozen dataclasses (usable in ``isinstance``
  checks and ``match`` statements).
- ``event_name(event) -> str``: the snake_case class name, the ``"event"`` key of the
  JSONL export (``ModelCallCompleted`` -> ``"model_call_completed"``).

Invariants (shared by every event):
- Every event starts with ``scope: EventScope`` and ``occurred_at: float`` (wall-clock
  seconds, set by the emitter); no event has separate ``agent_path`` or ``thread_id``
  fields.
- Model identifiers in events are the neutral ids that were requested, and every
  model-call event names the ``provider_name`` that served it.
- Every ``*_preview`` field was made by the emitter with ``EventDispatcher.preview``.
  Prompt version labels reach the logs through ``AgentRunStarted`` and
  ``GateVerdictIssued``.

This module does NOT emit, format or aggregate events, and raises nothing.
"""

import re

from base_harness.observability.agent_events import (
    AgentRunFinished,
    AgentRunStarted,
    GateVerdictIssued,
    StructuredOutputAccepted,
    StructuredOutputRejected,
)
from base_harness.observability.call_events import (
    ModelCallCompleted,
    ModelCallFailed,
    ModelCallStarted,
    ToolCallCompleted,
    ToolCallStarted,
)

__all__ = [
    "AgentRunFinished",
    "AgentRunStarted",
    "GateVerdictIssued",
    "HarnessEvent",
    "ModelCallCompleted",
    "ModelCallFailed",
    "ModelCallStarted",
    "StructuredOutputAccepted",
    "StructuredOutputRejected",
    "ToolCallCompleted",
    "ToolCallStarted",
    "event_name",
]

# ---- Union ----

HarnessEvent = (
    AgentRunStarted
    | AgentRunFinished
    | ModelCallStarted
    | ModelCallCompleted
    | ModelCallFailed
    | ToolCallStarted
    | ToolCallCompleted
    | StructuredOutputRejected
    | StructuredOutputAccepted
    | GateVerdictIssued
)

# ---- Naming ----

# A position before an upper-case letter, except at the start of the name.
_WORD_BOUNDARY = re.compile(r"(?<!^)(?=[A-Z])")


def event_name(event: HarnessEvent) -> str:
    """Return the snake_case name of the event's class, for the JSONL export."""
    class_name = type(event).__name__

    return _WORD_BOUNDARY.sub("_", class_name).lower()
