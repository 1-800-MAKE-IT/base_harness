"""The transcript the gate verifier reads: one plain line per message block, tail kept.

Contract
--------
Public name:
- ``render_transcript(messages, *, max_characters) -> str`` writes one line per block,
  joined with newlines:
  - a message whose content is a string gives one ``USER: <text>`` or
    ``ASSISTANT: <text>`` line;
  - a ``text`` block gives ``USER: <text>`` or ``ASSISTANT: <text>``, by the message's
    role;
  - a ``tool_use`` block gives ``TOOL CALL <name> <json.dumps(input, sort_keys=True)>``;
  - a ``tool_result`` block gives ``TOOL RESULT: <content>``, or
    ``TOOL RESULT (error): <content>`` when ``is_error`` is true (the library's tool
    results always hold string content);
  - ``thinking`` and ``redacted_thinking`` blocks are skipped.
  When the result is longer than ``max_characters``, it keeps the **last**
  ``max_characters`` characters, prefixed with the line
  ``[earlier transcript truncated]``.

Inputs: the graph state's messages, plain block dicts of the kinds in
``ContentBlockParameter`` (the only blocks the library builds or reads).

This module does NOT call the verifier or render the review prompt (``gate_node.py``).
"""

import json
from collections.abc import Sequence
from typing import Final, cast

from base_harness.types import ContentBlockParameter, ConversationMessage

_TRUNCATION_PREFIX: Final = "[earlier transcript truncated]\n"

# ---- Transcript ----


def render_transcript(messages: Sequence[ConversationMessage], *, max_characters: int) -> str:
    """Return one line per block of ``messages``, keeping the last ``max_characters``."""
    lines: list[str] = []

    for message in messages:
        speaker = message["role"].upper()
        content = message["content"]

        # ---- String content: one line ----
        if isinstance(content, str):
            lines.append(f"{speaker}: {content}")
            continue

        # ---- Blocks: one line each; thinking blocks are skipped ----
        for block in cast(Sequence[ContentBlockParameter], content):
            if block["type"] == "text":
                lines.append(f"{speaker}: {block['text']}")

            elif block["type"] == "tool_use":
                arguments_json = json.dumps(block["input"], sort_keys=True)
                lines.append(f"TOOL CALL {block['name']} {arguments_json}")

            elif block["type"] == "tool_result":
                label = "TOOL RESULT (error)" if block["is_error"] else "TOOL RESULT"
                lines.append(f"{label}: {block['content']}")

    transcript = "\n".join(lines)

    # ---- Truncation: keep the tail ----
    if len(transcript) <= max_characters:
        return transcript

    return _TRUNCATION_PREFIX + transcript[-max_characters:]
