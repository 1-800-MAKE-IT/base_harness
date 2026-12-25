"""Unit tests for ``base_harness.types.tool_calls``.

Contract under test
-------------------
- ``ToolCall`` is frozen and copies its ``arguments`` into a read-only
  ``ImmutableMapping``, so it survives ``copy.deepcopy`` and ``pickle`` (checkpoints).
- ``tool_calls_in_message`` extracts ``tool_use`` blocks in order, ignores every other
  block (server and MCP tools run on the API side), and returns ``()`` for string content.
- Tool names are wrapped, never validated: an unknown tool must reach the executor, which
  turns it into an error tool result.
"""

import copy
import dataclasses
import pickle
from typing import cast

import pytest

from base_harness.types import (
    ConversationMessage,
    ImmutableMapping,
    ToolCall,
    ToolCallIdentifier,
    ToolName,
    tool_calls_in_message,
)


def test_tool_call_is_immutable_and_survives_copies() -> None:
    raw_arguments: dict[str, object] = {"terms": ["a"]}
    tool_call = ToolCall(ToolCallIdentifier("toolu_1"), ToolName("search"), raw_arguments)

    raw_arguments["terms"] = "changed"

    assert tool_call.arguments == {"terms": ["a"]}
    with pytest.raises(dataclasses.FrozenInstanceError):
        tool_call.tool_name = ToolName("other")  # type: ignore[misc]  # proving immutability

    for restored in [copy.deepcopy(tool_call), pickle.loads(pickle.dumps(tool_call))]:
        assert restored == tool_call
        assert type(restored.arguments) is ImmutableMapping


def test_only_local_tool_calls_are_extracted_in_order() -> None:
    message = cast(
        "ConversationMessage",
        {
            "role": "assistant",
            "content": [
                {"type": "text", "text": "Running two tools."},
                {"type": "tool_use", "id": "toolu_1", "name": "calculator", "input": {"a": 1}},
                {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web", "input": {}},
                {"type": "mcp_tool_use", "id": "mcptoolu_1", "name": "lookup", "input": {}},
                {"type": "tool_use", "id": "toolu_2", "name": "Not-A-Real-Tool", "input": {}},
            ],
        },
    )

    assert tool_calls_in_message(message) == (
        ToolCall(ToolCallIdentifier("toolu_1"), ToolName("calculator"), {"a": 1}),
        ToolCall(ToolCallIdentifier("toolu_2"), ToolName("Not-A-Real-Tool"), {}),
    )


def test_string_content_gives_no_tool_calls() -> None:
    assert tool_calls_in_message({"role": "assistant", "content": "Just text."}) == ()
