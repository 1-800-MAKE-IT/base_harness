"""The values that cross the model client's boundary: one request in, one response out.

Contract
--------
Public names (frozen, slotted dataclasses):
- ``ModelRequest``: everything one model call needs.
  - ``scope: EventScope``: the thread, run and agent path every event of the call carries;
  - ``settings: ModelSettings``: the model and the request shape;
  - ``system_prompt: str``: the rendered system prompt;
  - ``messages: tuple[ConversationMessage, ...]``: the conversation so far (graph state;
    the client never changes it);
  - ``tools: tuple[ToolParam, ...]``: the tool definitions, already in their final order;
  - ``budget: RunBudgetLedger``: the run's ledger, which the call reserves and records in;
  - ``output_schema: Mapping[str, object] | None`` (default ``None``): ``None`` asks for a
    free-form reply; a JSON schema asks for structured output (the gate, L10).
- ``ModelResponse``: one completed call.
  - ``message: ConversationMessage``: ``{"role": "assistant", "content": [block dicts]}``;
  - ``tool_calls: tuple[ToolCall, ...]``: the message's ``tool_use`` blocks, in order;
  - ``usage: TokenUsage``: the call's token usage;
  - ``stop_reason: str``: the API's stop reason.

Inputs and outputs: agents build a ``ModelRequest``; ``ClaudeModelClient.call`` returns a
``ModelResponse``.

Invariants: both are plain values with no behaviour; the ledger is the only mutable
object a request holds.

This module does NOT validate requests, build API parameters or call models.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from anthropic.types import ToolParam

from base_harness.models.model_settings import ModelSettings
from base_harness.observability import EventScope
from base_harness.runtime import RunBudgetLedger
from base_harness.types import ConversationMessage, TokenUsage, ToolCall

# ---- Request ----


@dataclass(frozen=True, slots=True)
class ModelRequest:
    """Everything one model call needs: scope, settings, prompt, history, tools and budget."""

    scope: EventScope
    settings: ModelSettings
    system_prompt: str
    messages: tuple[ConversationMessage, ...]
    tools: tuple[ToolParam, ...]  # already in final order
    budget: RunBudgetLedger
    output_schema: Mapping[str, object] | None = None  # None: free-form reply; set: the gate


# ---- Response ----


@dataclass(frozen=True, slots=True)
class ModelResponse:
    """One completed model call: the assistant message, its tool calls, usage and stop reason."""

    message: ConversationMessage  # {"role": "assistant", "content": [block dicts]}
    tool_calls: tuple[ToolCall, ...]
    usage: TokenUsage
    stop_reason: str
