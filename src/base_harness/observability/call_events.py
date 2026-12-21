"""Observability events for external calls: model requests and tool calls.

Contract
--------
Public names (frozen, slotted dataclasses; re-exported by ``events.py``, which is the
module callers import from):
- Model calls: ``ModelCallStarted``, ``ModelCallCompleted`` and ``ModelCallFailed``.
  Model identifiers are always the neutral ids that were requested (never
  ``message.model``), and every model-call event names the ``provider_name`` that
  served it. ``ModelCallCompleted.estimated_cost`` is the call's cost from the
  provider's prices, or ``None`` when the model has no price.
- Tool calls: ``ToolCallStarted`` and ``ToolCallCompleted``.

Every event starts with ``scope: EventScope`` and ``occurred_at: float`` (wall-clock
seconds, set by the emitter); ``EventScope`` comes from ``event_scope.py``.

Invariants:
- Events are immutable values. ``text_preview``, ``arguments_preview`` and
  ``output_preview`` were made by the emitter with ``EventDispatcher.preview``.
- ``ModelCallCompleted`` is the only source of token usage and cost for metrics.

This module exists so that ``events.py`` stays short; it does NOT emit, format or
aggregate events, and raises nothing.
"""

from dataclasses import dataclass

from base_harness.observability.event_scope import EventScope
from base_harness.types import ModelIdentifier, TokenUsage, ToolCallIdentifier, ToolName

# ---- Model calls ----


@dataclass(frozen=True, slots=True)
class ModelCallStarted:
    """A model request is about to be sent."""

    scope: EventScope
    occurred_at: float
    model_identifier: ModelIdentifier
    provider_name: str
    message_count: int


@dataclass(frozen=True, slots=True)
class ModelCallCompleted:
    """A model response arrived (any stop reason, refusals included)."""

    scope: EventScope
    occurred_at: float
    model_identifier: ModelIdentifier
    provider_name: str
    usage: TokenUsage
    estimated_cost: float | None
    latency_seconds: float
    stop_reason: str
    text_preview: str
    tool_call_names: tuple[ToolName, ...]
    request_identifier: str | None


@dataclass(frozen=True, slots=True)
class ModelCallFailed:
    """A model request failed with a translated error."""

    scope: EventScope
    occurred_at: float
    model_identifier: ModelIdentifier
    provider_name: str
    error_code: str
    latency_seconds: float


# ---- Tool calls ----


@dataclass(frozen=True, slots=True)
class ToolCallStarted:
    """A tool call is about to run."""

    scope: EventScope
    occurred_at: float
    tool_name: ToolName
    tool_call_identifier: ToolCallIdentifier
    arguments_preview: str


@dataclass(frozen=True, slots=True)
class ToolCallCompleted:
    """A tool call finished, successfully or with an error result."""

    scope: EventScope
    occurred_at: float
    tool_name: ToolName
    tool_call_identifier: ToolCallIdentifier
    succeeded: bool
    error_code: str | None
    duration_seconds: float
    output_preview: str
