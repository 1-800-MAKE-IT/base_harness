"""Unit tests for ``base_harness.types.messages``.

Contract under test
-------------------
- ``user_text_message`` builds a user message with one text block.
- ``tool_result_block`` builds a ``tool_result`` block with an explicit ``is_error``.
- ``user_tool_results_message`` puts every result in ONE user message, in order, in a new
  content list; no results raise ``ToolError`` (the API rejects an empty user message).
- ``text_of_message`` joins text blocks, skips other blocks, and returns string content
  unchanged.
"""

import pytest

from base_harness.errors import ToolError
from base_harness.types import (
    ConversationMessage,
    ToolCallIdentifier,
    text_of_message,
    tool_result_block,
    user_text_message,
    user_tool_results_message,
)


def test_user_text_message_shape() -> None:
    assert user_text_message("Hello") == {
        "role": "user",
        "content": [{"type": "text", "text": "Hello"}],
    }


def test_tool_results_go_in_one_message_in_order() -> None:
    blocks = [
        tool_result_block(ToolCallIdentifier("toolu_1"), "one", is_error=False),
        tool_result_block(ToolCallIdentifier("toolu_2"), "two", is_error=True),
    ]

    message = user_tool_results_message(blocks)

    assert message == {
        "role": "user",
        "content": [
            {
                "type": "tool_result",
                "tool_use_id": "toolu_1",
                "content": "one",
                "is_error": False,
            },
            {
                "type": "tool_result",
                "tool_use_id": "toolu_2",
                "content": "two",
                "is_error": True,
            },
        ],
    }
    assert message["content"] is not blocks


def test_tool_results_message_without_results_is_rejected() -> None:
    with pytest.raises(ToolError, match="at least one tool_result block"):
        user_tool_results_message([])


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
    assert text_of_message({"role": "user", "content": "plain text"}) == "plain text"
