"""Conversation message types (aliases of the SDK's) and constructors for plain message dicts.

Contract
--------
Public names:
- ``ConversationMessage``: alias of ``anthropic.types.MessageParam`` (the user,
  assistant and system message TypedDicts). The graph state stores these as plain dicts.
- ``ContentBlockParameter``: the union of the block TypedDicts the library builds or
  reads: text, tool use, tool result, thinking and redacted thinking.
- ``user_text_message(text) -> ConversationMessage``: a user message with one text block.
- ``tool_result_block(tool_call_identifier, content, *, is_error) -> ToolResultBlockParam``:
  a ``tool_result`` block with string content; ``is_error`` is always present.
- ``user_tool_results_message(blocks, *, trailing_text=None) -> ConversationMessage``:
  all the tool results of one assistant message in ONE user message, in the given
  order, with an optional text block after them. Empty ``blocks`` raise ``ToolError``
  (a caller bug: an assistant message without tool calls needs no results message, and
  the API rejects a user message with empty content).
- ``text_of_message(message) -> str``: the message's text blocks joined with no
  separator (for transcripts); string content is returned as is.

Invariants:
- Every constructor returns new plain dicts and lists, never shared with the inputs'
  containers (the block dicts passed to ``user_tool_results_message`` are placed as given).
- History is append-only, so there is no helper that changes a message.
- Readers accept both plain block dicts and SDK response block models (as produced by
  ``Message.to_param()``).

This module does NOT validate message order or roles; the API and the agents do.
"""

from collections.abc import Sequence

from anthropic.types import (
    MessageParam,
    RedactedThinkingBlockParam,
    TextBlock,
    TextBlockParam,
    ThinkingBlockParam,
    ToolResultBlockParam,
    ToolUseBlockParam,
    UserMessageParam,
)
from pydantic import BaseModel

from base_harness.errors import ToolError
from base_harness.types.identifiers import ToolCallIdentifier

# ---- Type aliases ----

ConversationMessage = MessageParam

ContentBlockParameter = (
    TextBlockParam
    | ToolUseBlockParam
    | ToolResultBlockParam
    | ThinkingBlockParam
    | RedactedThinkingBlockParam
)


# ---- Constructors ----


def user_text_message(text: str) -> ConversationMessage:
    """Return a user message holding one text block."""
    text_block = TextBlockParam(type="text", text=text)

    return UserMessageParam(role="user", content=[text_block])


def tool_result_block(
    tool_call_identifier: ToolCallIdentifier,
    content: str,
    *,
    is_error: bool,
) -> ToolResultBlockParam:
    """Return a ``tool_result`` block answering the tool call ``tool_call_identifier``."""
    return ToolResultBlockParam(
        type="tool_result",
        tool_use_id=tool_call_identifier,
        content=content,
        is_error=is_error,
    )


def user_tool_results_message(
    blocks: Sequence[ToolResultBlockParam],
    *,
    trailing_text: str | None = None,
) -> ConversationMessage:
    """Return one user message holding every tool result, then the optional trailing text.

    Args:
        blocks: The ``tool_result`` blocks, in tool call order.
        trailing_text: Text placed after the results (for example a reminder), or ``None``.

    Returns:
        A new user message dict.

    Raises:
        ToolError: ``blocks`` is empty.
    """
    if len(blocks) == 0:
        raise ToolError(
            "A tool results message needs at least one tool_result block.",
            hint="Build a tool results message only for an assistant message with tool calls.",
        )

    content: list[ToolResultBlockParam | TextBlockParam] = list(blocks)

    if trailing_text is not None:
        content.append(TextBlockParam(type="text", text=trailing_text))

    return UserMessageParam(role="user", content=content)


# ---- Readers ----


def text_of_message(message: ConversationMessage) -> str:
    """Return the concatenated text blocks of a message (string content as is)."""
    content = message["content"]

    if isinstance(content, str):
        return content

    text_parts: list[str] = []

    for block in content:
        if isinstance(block, TextBlock):
            text_parts.append(block.text)
            continue

        if isinstance(block, BaseModel):
            continue

        if block["type"] == "text":
            text_parts.append(block["text"])

    return "".join(text_parts)
