"""Unit tests for ``base_harness.types.messages``.

Contract under test
-------------------
- ``user_text_message`` builds a user message with one text block.
- ``tool_result_block`` builds a ``tool_result`` block with string content and an
  explicit ``is_error``.
- ``user_tool_results_message`` puts every result in ONE user message, in order, with
  an optional trailing text block, in a new content list; no results raise
  ``ToolError`` (the API rejects an empty user message).
- ``text_of_message`` joins text blocks (dicts or SDK models), skips other blocks, and
  returns string content unchanged.
- The ``ContentBlockParameter`` alias is usable at runtime.

These tests use plain dicts and real ``anthropic.types`` models only.
"""

import types as standard_types

import pytest
from anthropic.types import Message, TextBlock, ToolUseBlock, Usage

from base_harness.errors import ToolError
from base_harness.types import (
    ContentBlockParameter,
    ConversationMessage,
    ToolCallIdentifier,
    text_of_message,
    tool_result_block,
    user_text_message,
    user_tool_results_message,
)

# ---- Constructors ----


def test_user_text_message_shape() -> None:
    assert user_text_message("Hello") == {
        "role": "user",
        "content": [{"type": "text", "text": "Hello"}],
    }


def test_tool_result_block_shape() -> None:
    block = tool_result_block(ToolCallIdentifier("toolu_1"), "42", is_error=False)

    assert block == {
        "type": "tool_result",
        "tool_use_id": "toolu_1",
        "content": "42",
        "is_error": False,
    }


def test_tool_result_block_marks_errors() -> None:
    block = tool_result_block(ToolCallIdentifier("toolu_2"), "boom", is_error=True)

    assert block["is_error"] is True


def test_tool_results_go_in_one_message_in_order() -> None:
    first = tool_result_block(ToolCallIdentifier("toolu_1"), "one", is_error=False)
    second = tool_result_block(ToolCallIdentifier("toolu_2"), "two", is_error=True)
    blocks = [first, second]

    message = user_tool_results_message(blocks)

    assert message == {"role": "user", "content": [first, second]}
    assert message["content"] is not blocks


def test_tool_results_message_with_trailing_text() -> None:
    first = tool_result_block(ToolCallIdentifier("toolu_1"), "one", is_error=False)

    message = user_tool_results_message([first], trailing_text="Call emit_output next.")

    assert message == {
        "role": "user",
        "content": [first, {"type": "text", "text": "Call emit_output next."}],
    }


@pytest.mark.parametrize("trailing_text", [None, "Call emit_output next."])
def test_tool_results_message_without_results_is_rejected(trailing_text: str | None) -> None:
    with pytest.raises(ToolError) as caught:
        user_tool_results_message([], trailing_text=trailing_text)

    assert type(caught.value) is ToolError
    assert "at least one tool_result block" in caught.value.message


# ---- Readers ----


def test_text_of_string_content() -> None:
    message: ConversationMessage = {"role": "user", "content": "plain text"}

    assert text_of_message(message) == "plain text"


def test_text_of_message_joins_text_blocks_and_skips_others() -> None:
    message: ConversationMessage = {
        "role": "assistant",
        "content": [
            {"type": "thinking", "thinking": "hmm", "signature": "sig_1"},
            {"type": "text", "text": "Checking "},
            {"type": "tool_use", "id": "toolu_1", "name": "calculator", "input": {}},
            {"type": "text", "text": "now."},
        ],
    }

    assert text_of_message(message) == "Checking now."


def test_text_of_message_without_text_is_empty() -> None:
    first = tool_result_block(ToolCallIdentifier("toolu_1"), "one", is_error=False)

    assert text_of_message(user_tool_results_message([first])) == ""


def test_text_of_message_reads_sdk_models() -> None:
    sdk_message = Message(
        id="msg_1",
        type="message",
        role="assistant",
        model="anthropic.claude-opus-5-5",
        content=[
            TextBlock(type="text", text="Hello "),
            ToolUseBlock(type="tool_use", id="toolu_1", name="calculator", input={}),
            TextBlock(type="text", text="world"),
        ],
        stop_reason="tool_use",
        stop_sequence=None,
        usage=Usage(input_tokens=1, output_tokens=1),
    )

    assert text_of_message(sdk_message.to_param()) == "Hello world"


def test_content_block_parameter_is_a_runtime_union() -> None:
    assert isinstance(ContentBlockParameter, standard_types.UnionType)
