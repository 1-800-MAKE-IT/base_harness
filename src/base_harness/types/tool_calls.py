"""Tool calls requested by the model, as immutable values extracted from assistant messages.

Contract
--------
Public names:
- ``ToolCall``: frozen, slotted dataclass ``{tool_call_identifier: ToolCallIdentifier,
  tool_name: ToolName, arguments: Mapping[str, object]}``. ``arguments`` is copied into
  a read-only ``ImmutableMapping`` on construction. A ``ToolCall`` never enters the graph
  state: the state holds the messages, and the calls are read from them.
- ``tool_calls_in_message(message) -> tuple[ToolCall, ...]``: the ``tool_use`` blocks
  of a message, in order. It reads plain block dicts,
  returns ``()`` for string content or a message without tool calls, and ignores every
  other block type, ``server_tool_use`` and ``mcp_tool_use`` included (those tools run
  on the API side and must never be executed locally).

Invariants:
- Tool names are wrapped, not validated: the model may name a tool that does not exist,
  and the tool executor must turn that into an error tool result (self-healing), not a
  crash.
- Only the top-level ``arguments`` mapping is read-only; nested values are those the
  model sent.

This module does NOT parse arguments against a tool's model; ``tools`` does that.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import cast

from base_harness.types.identifiers import ToolCallIdentifier, ToolName
from base_harness.types.immutable_mapping import ImmutableMapping
from base_harness.types.messages import ContentBlockParameter, ConversationMessage

# ---- Value type ----


@dataclass(frozen=True, slots=True)
class ToolCall:
    """One tool call requested by the model."""

    tool_call_identifier: ToolCallIdentifier
    tool_name: ToolName
    arguments: Mapping[str, object]

    def __post_init__(self) -> None:
        read_only_arguments = ImmutableMapping(self.arguments)

        # Frozen dataclasses set derived fields through object.__setattr__.
        object.__setattr__(self, "arguments", read_only_arguments)


# ---- Extraction ----


def tool_calls_in_message(message: ConversationMessage) -> tuple[ToolCall, ...]:
    """Return the tool calls of a message, in block order."""
    content = message["content"]

    if isinstance(content, str):
        return ()

    tool_calls: list[ToolCall] = []

    for block in cast(Sequence[ContentBlockParameter], content):
        if block["type"] == "tool_use":
            tool_calls.append(
                ToolCall(
                    tool_call_identifier=ToolCallIdentifier(block["id"]),
                    tool_name=ToolName(block["name"]),
                    arguments=block["input"],
                )
            )

    return tuple(tool_calls)
