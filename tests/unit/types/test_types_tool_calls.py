"""Unit tests for ``base_harness.types.tool_calls``.

Contract under test
-------------------
- ``ToolCall`` copies its ``arguments`` into a read-only ``ImmutableMapping`` and is
  frozen; it survives ``copy.deepcopy`` and ``pickle`` with read-only arguments.
- ``tool_calls_in_message`` extracts ``tool_use`` blocks in order from plain dicts and
  from SDK ``ToolUseBlock`` models, ignores other blocks (server and MCP tool blocks
  included), and returns ``()`` for string content.
- Tool names are wrapped, never validated (unknown or badly named tools must reach the
  executor, which turns them into error tool results).

These tests use plain dicts and real ``anthropic.types`` models only.
"""

import copy
import dataclasses
import pickle
from typing import cast

import pytest
from anthropic.types import Message, TextBlock, ToolUseBlock, Usage

from base_harness.types import (
    ConversationMessage,
    ImmutableMapping,
    ToolCall,
    ToolCallIdentifier,
    ToolName,
    tool_calls_in_message,
    user_text_message,
)

# ---- Value type ----


def test_tool_call_arguments_are_a_read_only_copy() -> None:
    raw_arguments: dict[str, object] = {"expression": "1 + 1"}
    tool_call = ToolCall(ToolCallIdentifier("toolu_1"), ToolName("calculator"), raw_arguments)

    raw_arguments["expression"] = "changed"

    assert tool_call.arguments == {"expression": "1 + 1"}
    with pytest.raises(TypeError):
        tool_call.arguments["expression"] = "2"  # type: ignore[index]  # proving immutability


def test_tool_call_is_frozen() -> None:
    tool_call = ToolCall(ToolCallIdentifier("toolu_1"), ToolName("calculator"), {})

    with pytest.raises(dataclasses.FrozenInstanceError):
        tool_call.tool_name = ToolName("other")  # type: ignore[misc]  # proving immutability


def test_tool_call_survives_deepcopy_with_detached_arguments() -> None:
    tool_call = ToolCall(ToolCallIdentifier("toolu_1"), ToolName("search"), {"terms": ["a"]})

    copied = copy.deepcopy(tool_call)

    assert copied == tool_call
    assert type(copied.arguments) is ImmutableMapping
    assert copied.arguments["terms"] is not tool_call.arguments["terms"]
    with pytest.raises(TypeError):
        copied.arguments["terms"] = []  # type: ignore[index]  # proving immutability


def test_tool_call_survives_pickle_round_trip() -> None:
    tool_call = ToolCall(ToolCallIdentifier("toolu_1"), ToolName("search"), {"limit": 3})

    restored = pickle.loads(pickle.dumps(tool_call))

    assert restored == tool_call
    assert type(restored.arguments) is ImmutableMapping
    with pytest.raises(TypeError):
        restored.arguments["limit"] = 4  # type: ignore[index]  # proving immutability


# ---- Extraction ----


def test_extracts_tool_use_dicts_in_order() -> None:
    message: ConversationMessage = {
        "role": "assistant",
        "content": [
            {"type": "thinking", "thinking": "plan", "signature": "sig_1"},
            {"type": "text", "text": "Running two tools."},
            {"type": "tool_use", "id": "toolu_1", "name": "calculator", "input": {"a": 1}},
            {"type": "tool_use", "id": "toolu_2", "name": "Not-A-Real-Tool", "input": {}},
        ],
    }

    tool_calls = tool_calls_in_message(message)

    assert tool_calls == (
        ToolCall(ToolCallIdentifier("toolu_1"), ToolName("calculator"), {"a": 1}),
        ToolCall(ToolCallIdentifier("toolu_2"), ToolName("Not-A-Real-Tool"), {}),
    )


def test_server_and_mcp_tool_blocks_are_ignored() -> None:
    # Server and MCP tools run on the API side; running them locally would be wrong.
    server_block = {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search"}
    mcp_block = {"type": "mcp_tool_use", "id": "mcptoolu_1", "name": "lookup"}
    local_block = {"type": "tool_use", "id": "toolu_1", "name": "calculator", "input": {}}
    message = cast(
        "ConversationMessage",
        {
            "role": "assistant",
            "content": [
                server_block | {"input": {"query": "news"}},
                mcp_block | {"server_name": "docs", "input": {}},
                local_block,
            ],
        },
    )

    assert tool_calls_in_message(message) == (
        ToolCall(ToolCallIdentifier("toolu_1"), ToolName("calculator"), {}),
    )


def test_extracts_sdk_tool_use_models() -> None:
    sdk_message = Message(
        id="msg_1",
        type="message",
        role="assistant",
        model="anthropic.claude-opus-5-5",
        content=[
            TextBlock(type="text", text="Calling."),
            ToolUseBlock(type="tool_use", id="toolu_9", name="calculator", input={"b": 2}),
        ],
        stop_reason="tool_use",
        stop_sequence=None,
        usage=Usage(input_tokens=1, output_tokens=1),
    )

    tool_calls = tool_calls_in_message(sdk_message.to_param())

    assert tool_calls == (
        ToolCall(ToolCallIdentifier("toolu_9"), ToolName("calculator"), {"b": 2}),
    )


def test_message_without_tool_calls_gives_empty_tuple() -> None:
    assert tool_calls_in_message(user_text_message("No tools here.")) == ()


def test_string_content_gives_empty_tuple() -> None:
    message: ConversationMessage = {"role": "assistant", "content": "Just text."}

    assert tool_calls_in_message(message) == ()
