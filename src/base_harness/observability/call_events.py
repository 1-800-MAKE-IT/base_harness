"""Observability events for external calls: model requests and tool calls.

Contract
--------
Public names (frozen, slotted dataclasses; re-exported by ``events.py``, which is the
module callers import from):
- Model calls: ``ModelCallStarted``, ``ModelCallCompleted``, ``ModelCallFailed``,
  ``ModelCallRetried`` and ``ModelRefusalFallbackUsed``. Model identifiers are always the
  neutral ids that were requested (never ``message.model``), and every model-call event
  names the ``provider_name`` that served it.
- Tool calls: ``ToolCallStarted`` and ``ToolCallCompleted``.

Every event starts with ``scope: EventScope`` and ``occurred_at: float`` (wall-clock
seconds, injected by the emitter from ``EventDispatcher.now()``).

Invariants:
- Events are immutable values. ``text_preview``, ``thinking_preview``,
  ``arguments_preview`` and ``output_preview`` were made by the emitting site with
  ``EventDispatcher.preview`` (which owns the preview limit).
- ``ModelCallCompleted.usage`` is the only source of token usage for metrics.

This module exists so that ``events.py`` stays within the file-length rule; it does NOT
emit, format or aggregate events, and raises nothing.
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
    prompt_version_labels: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ModelCallCompleted:
    """A model response arrived (any stop reason, refusals included)."""

    scope: EventScope
    occurred_at: float
    model_identifier: ModelIdentifier
    provider_name: str
    usage: TokenUsage
    latency_seconds: float
    stop_reason: str
    text_preview: str
    thinking_preview: str
    tool_call_names: tuple[ToolName, ...]
    prompt_version_labels: tuple[str, ...]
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


@dataclass(frozen=True, slots=True)
class ModelCallRetried:
    """A failed model request will be retried after a delay."""

    scope: EventScope
    occurred_at: float
    model_identifier: ModelIdentifier
    provider_name: str
    attempt: int
    error_code: str
    delay_seconds: float


@dataclass(frozen=True, slots=True)
class ModelRefusalFallbackUsed:
    """A refused request is being retried once on the fallback model."""

    scope: EventScope
    occurred_at: float
    original_model_identifier: ModelIdentifier
    fallback_model_identifier: ModelIdentifier
    provider_name: str
    category: str | None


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
