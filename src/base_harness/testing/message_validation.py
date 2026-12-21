"""The conversation rules of the Messages protocol that catch our agent loop's history bugs.

Contract
--------
``message_violations(body) -> tuple[str, ...]`` returns one sentence per broken rule
(describing its first offence), in rule order:
1. ``messages`` is a non-empty list, and the first and the last message have role
   ``user``. When ``messages`` is not a non-empty list, that is the only sentence.
2. Roles alternate ``user``/``assistant``.
3. Every message has non-empty content, and no text block has empty text (also inside
   a ``tool_result``'s content).
4. Every ``tool_use`` id in an assistant message is answered by exactly one
   ``tool_result`` in the next message. Those ``tool_result`` blocks come first in that
   message, and every ``tool_result`` answers a ``tool_use`` of the message immediately
   before it.
5. ``tool_use`` ids are unique across the conversation.

Invariants
----------
- Pure: it never mutates the body. Messages and blocks are JSON objects, as the SDK
  sends them; a string content has no blocks, so only its emptiness is checked.

Request-level rules (model, tools, cache markers, sampling) live in
``request_validation``.
"""

from collections.abc import Mapping, Sequence
from typing import cast

# ---- Entry point ------------------------------------------------------------------------


def message_violations(body: Mapping[str, object]) -> tuple[str, ...]:
    """One sentence per broken conversation rule; ``()`` when the history is valid."""
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        return ("messages must be a non-empty list.",)

    conversation = cast(list[Mapping[str, object]], messages)
    sentences = (
        _end_role_violation(conversation),
        _alternation_violation(conversation),
        _empty_content_violation(conversation),
        _tool_pairing_violation(conversation),
        _duplicate_tool_use_violation(conversation),
    )

    return tuple(sentence for sentence in sentences if sentence is not None)


# ---- Rules 1 to 3: roles and content ----------------------------------------------------


def _end_role_violation(messages: Sequence[Mapping[str, object]]) -> str | None:
    """Rule 1: the first and the last message are user messages."""
    first_role = messages[0].get("role")
    last_role = messages[-1].get("role")
    if first_role == "user" and last_role == "user":
        return None

    return (
        "the first and the last message must have role 'user', got "
        f"{first_role!r} and {last_role!r}."
    )


def _alternation_violation(messages: Sequence[Mapping[str, object]]) -> str | None:
    """Rule 2: each message has the other role than the one before it."""
    for index in range(1, len(messages)):
        role = messages[index].get("role")
        previous_role = messages[index - 1].get("role")

        if role == previous_role or role not in ("user", "assistant"):
            return (
                f"messages[{index}] has role {role!r} after {previous_role!r}; roles must "
                "alternate user/assistant."
            )

    return None


def _empty_content_violation(messages: Sequence[Mapping[str, object]]) -> str | None:
    """Rule 3: no empty content and no empty text block."""
    for index, message in enumerate(messages):
        if not message.get("content"):
            return f"messages[{index}] has empty content."

        for block in _blocks(message):
            nested_blocks = _blocks(block) if block.get("type") == "tool_result" else ()

            for text_block in (block, *nested_blocks):
                if text_block.get("type") == "text" and not text_block.get("text"):
                    return f"messages[{index}] has a text block with empty text."

    return None


# ---- Rules 4 and 5: tool pairing --------------------------------------------------------


def _tool_pairing_violation(messages: Sequence[Mapping[str, object]]) -> str | None:
    """Rule 4: every tool_use answered once, next; tool_results first and never orphaned."""
    for index, message in enumerate(messages):
        previous_ids = _block_ids(messages[index - 1], "tool_use", "id") if index > 0 else []
        is_last = index == len(messages) - 1
        next_result_ids = (
            [] if is_last else _block_ids(messages[index + 1], "tool_result", "tool_use_id")
        )

        for identifier in _block_ids(message, "tool_use", "id"):
            if next_result_ids.count(identifier) != 1:
                return (
                    f"messages[{index}]: tool_use {identifier!r} must be answered by exactly "
                    "one tool_result in the next message."
                )

        for identifier in _block_ids(message, "tool_result", "tool_use_id"):
            if identifier not in previous_ids:
                return (
                    f"messages[{index}]: tool_result for {identifier!r} answers no tool_use "
                    "of the message before it."
                )

        block_types = [block.get("type") for block in _blocks(message)]
        result_count = block_types.count("tool_result")
        if block_types[:result_count] != ["tool_result"] * result_count:
            return f"messages[{index}]: tool_result blocks must come before every other block."

    return None


def _duplicate_tool_use_violation(messages: Sequence[Mapping[str, object]]) -> str | None:
    """Rule 5: no tool_use id appears twice in the conversation."""
    seen_ids: set[object] = set()

    for index, message in enumerate(messages):
        for identifier in _block_ids(message, "tool_use", "id"):
            if identifier in seen_ids:
                return f"messages[{index}]: tool_use id {identifier!r} is used more than once."

            seen_ids.add(identifier)

    return None


# ---- Blocks -----------------------------------------------------------------------------


def _blocks(container: Mapping[str, object]) -> Sequence[Mapping[str, object]]:
    """The content blocks of a message or tool_result; a string content has none."""
    content = container.get("content")
    if isinstance(content, list):
        return cast(list[Mapping[str, object]], content)

    return ()


def _block_ids(message: Mapping[str, object], block_type: str, id_field: str) -> list[object]:
    """The ``id_field`` of each of the message's ``block_type`` blocks, in order."""
    return [block.get(id_field) for block in _blocks(message) if block.get("type") == block_type]
