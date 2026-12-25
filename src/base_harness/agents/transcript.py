"""The transcript the gate verifier reads: one plain entry per message block, tail kept.

Contract
--------
Public name:
- ``render_transcript(messages, *, max_characters) -> str`` writes one entry per block,
  joined with newlines. The further lines of an entry are indented, so no text inside the
  conversation can pass for another entry or for a heading of the review prompt:
  - a message whose content is a string gives ``USER: <text>`` or
    ``ASSISTANT: <text>``;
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

_CONTINUATION: Final = "\n    "

# ---- Transcript ----


def render_transcript(messages: Sequence[ConversationMessage], *, max_characters: int) -> str:
    """Return one entry per block of ``messages``, keeping the last ``max_characters``."""
    entries: list[str] = []

    for message in messages:
        speaker = message["role"].upper()
        content = message["content"]

        # ---- String content: one entry ----
        if isinstance(content, str):
            entries.append(f"{speaker}: {content}")
            continue

        # ---- Blocks: one entry each; thinking blocks are skipped ----
        for block in cast(Sequence[ContentBlockParameter], content):
            if block["type"] == "text":
                entries.append(f"{speaker}: {block['text']}")

            elif block["type"] == "tool_use":
                arguments_json = json.dumps(block["input"], sort_keys=True)
                entries.append(f"TOOL CALL {block['name']} {arguments_json}")

            elif block["type"] == "tool_result":
                label = "TOOL RESULT (error)" if block["is_error"] else "TOOL RESULT"
                entries.append(f"{label}: {block['content']}")

    transcript = "\n".join(_CONTINUATION.join(entry.splitlines()) for entry in entries)

    # ---- Truncation: keep the tail ----
    if len(transcript) <= max_characters:
        return transcript

    return _TRUNCATION_PREFIX + transcript[-max_characters:]
