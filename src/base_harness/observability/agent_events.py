"""Observability events for agent runs, structured output, gate verdicts and delegation.

Contract
--------
Public names (frozen, slotted dataclasses; re-exported by ``events.py``, which is the
module callers import from):
- Agent runs: ``AgentRunStarted`` (with the prompt version labels, and the run's
  ``RunSettings.run_label`` and ``RunSettings.tags`` as ``run_label`` and ``run_tags``)
  and ``AgentRunFinished``. ``AgentRunFinished.usage`` covers this invocation and everything
  beneath it, as ``AgentResult.usage``; ``outcome`` is ``"succeeded"`` or ``"failed"``,
  with ``error_code`` set on failure.
- Structured output and gates: ``StructuredOutputRejected``, ``StructuredOutputMissing``,
  ``StructuredOutputAccepted`` and ``GateVerdictIssued``.
- Delegation: ``SubagentDelegationStarted`` and ``SubagentDelegationFinished``.

Every event starts with ``scope: EventScope`` and ``occurred_at: float`` (wall-clock
seconds, injected by the emitter from ``EventDispatcher.now()``).

Invariants:
- Events are immutable values; ``*_preview`` fields were made by the emitting site
  with ``EventDispatcher.preview``.
- ``AgentRunFinished.usage`` is informational: metrics never add it to token totals,
  which would double count the model calls beneath it.

This module exists so that ``events.py`` stays within the file-length rule; it does NOT
emit, format or aggregate events, and raises nothing.
"""

from dataclasses import dataclass
from typing import Literal

from base_harness.observability.event_scope import EventScope
from base_harness.types import AgentName, TokenUsage

# ---- Agent runs ----


@dataclass(frozen=True, slots=True)
class AgentRunStarted:
    """An agent invocation began."""

    scope: EventScope
    occurred_at: float
    agent_kind: str
    task_preview: str
    prompt_version_labels: tuple[str, ...]
    run_label: str | None
    run_tags: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AgentRunFinished:
    """An agent invocation ended, successfully or not."""

    scope: EventScope
    occurred_at: float
    model_call_count: int
    tool_call_count: int
    usage: TokenUsage
    duration_seconds: float
    outcome: Literal["succeeded", "failed"]
    error_code: str | None


# ---- Structured output and gates ----


@dataclass(frozen=True, slots=True)
class StructuredOutputRejected:
    """An emitted output failed validation; the feedback went back to the model."""

    scope: EventScope
    occurred_at: float
    attempt_number: int
    feedback_preview: str


@dataclass(frozen=True, slots=True)
class StructuredOutputMissing:
    """The model ended its turn without emitting the output; it was reminded."""

    scope: EventScope
    occurred_at: float
    attempt_number: int


@dataclass(frozen=True, slots=True)
class StructuredOutputAccepted:
    """The emitted output was accepted as the turn's result."""

    scope: EventScope
    occurred_at: float
    output_model_name: str


@dataclass(frozen=True, slots=True)
class GateVerdictIssued:
    """The gate verifier approved or rejected a candidate output."""

    scope: EventScope
    occurred_at: float
    approved: bool
    feedback_preview: str


# ---- Delegation ----


@dataclass(frozen=True, slots=True)
class SubagentDelegationStarted:
    """A supervisor delegated a task to a subagent."""

    scope: EventScope
    occurred_at: float
    subagent_name: AgentName
    task_preview: str


@dataclass(frozen=True, slots=True)
class SubagentDelegationFinished:
    """A delegated subagent run ended."""

    scope: EventScope
    occurred_at: float
    subagent_name: AgentName
    succeeded: bool
    error_code: str | None
