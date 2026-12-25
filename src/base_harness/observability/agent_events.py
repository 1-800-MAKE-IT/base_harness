"""Observability events for agent runs, structured output and gate verdicts.

Contract
--------
Public names (frozen, slotted dataclasses; re-exported by ``events.py``, which is the
module callers import from):
- Agent runs: ``AgentRunStarted`` (with the version labels of every prompt the agent uses,
  its gate's included, the application's ``git_commit`` when known, and the run's
  ``run_label`` and ``run_tags``) and ``AgentRunFinished``. ``outcome`` is
  ``"succeeded"`` or ``"failed"``, with ``error_code`` set on failure.
- Structured output: ``StructuredOutputRejected`` and ``StructuredOutputAccepted``.
- Gates: ``GateVerdictIssued``.

Every event starts with ``scope: EventScope`` and ``occurred_at: float`` (wall-clock
seconds, set by the emitter); ``EventScope`` comes from ``event_scope.py``.

Invariants:
- Events are immutable values; ``*_preview`` fields were made by the emitter with
  ``EventDispatcher.preview``.
- ``AgentRunFinished.usage`` is informational: metrics never add it to token totals,
  which would double count the model calls beneath it.

This module exists so that ``events.py`` stays short; it does NOT emit, format or
aggregate events, and raises nothing.
"""

from dataclasses import dataclass
from typing import Literal

from base_harness.observability.event_scope import EventScope
from base_harness.types import TokenUsage

# ---- Agent runs ----


@dataclass(frozen=True, slots=True)
class AgentRunStarted:
    """An agent invocation began."""

    scope: EventScope
    occurred_at: float
    agent_kind: Literal["react", "gated_react", "supervisor"]
    task_preview: str
    prompt_version_labels: tuple[str, ...]
    git_commit: str | None
    run_label: str | None
    run_tags: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class AgentRunFinished:
    """An agent invocation ended, successfully or not."""

    scope: EventScope
    occurred_at: float
    outcome: Literal["succeeded", "failed"]
    model_call_count: int
    usage: TokenUsage
    duration_seconds: float
    error_code: str | None


# ---- Structured output ----


@dataclass(frozen=True, slots=True)
class StructuredOutputRejected:
    """An emitted output failed validation; the feedback went back to the model."""

    scope: EventScope
    occurred_at: float
    feedback_preview: str


@dataclass(frozen=True, slots=True)
class StructuredOutputAccepted:
    """The emitted output passed validation; a gate may still reject it."""

    scope: EventScope
    occurred_at: float
    output_model_name: str


# ---- Gates ----


@dataclass(frozen=True, slots=True)
class GateVerdictIssued:
    """The gate verifier approved or rejected a candidate output."""

    scope: EventScope
    occurred_at: float
    approved: bool
    feedback_preview: str
