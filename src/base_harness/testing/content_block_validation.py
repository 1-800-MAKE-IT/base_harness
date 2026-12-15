"""Validate the content of every message in a Messages API ``messages`` list.

Contract
--------
``find_content_violations(messages) -> list[str]`` takes the message objects in order
and returns one readable message per violation:
- content must not be empty: missing, ``""`` or an empty list;
- content must be a string or a list; every list entry must be an object;
- text (string content or a ``text`` block) must contain non-whitespace characters;
- a ``text`` block in a ``user`` message must not carry non-empty ``citations``;
- ``document`` and ``image`` blocks are only allowed in ``user`` messages (the fake
  applies the rule to images as well as documents: stricter where unsure);
- an assistant ``thinking`` block needs a string ``thinking`` and a non-empty string
  ``signature``; a signature starting ``sig_`` comes from the fake (the only signer)
  and must equal ``fake_signature(thinking)``, so an edited block is caught;
- an assistant ``redacted_thinking`` block needs a non-empty string ``data``.

Invariants
----------
- Pure; never raises on odd shapes. Blocks nested inside ``tool_result`` content are
  not checked here.

Roles are checked in ``message_structure_validation``, tool pairing in
``tool_pairing_validation``.
"""

from collections.abc import Mapping, Sequence

from base_harness.testing.conversation_turns import json_sequence
from base_harness.testing.simulated_content import fake_signature

USER_ONLY_BLOCK_TYPES = ("document", "image")
FAKE_SIGNATURE_PREFIX = "sig_"


# ---- Messages --------------------------------------------------------------------------


def find_content_violations(messages: Sequence[Mapping[str, object]]) -> list[str]:
    """Return one message per content violation, message by message."""
    violations: list[str] = []

    for index, message in enumerate(messages):
        violations.extend(_message_violations(f"messages[{index}]", message))

    return violations


def _message_violations(location: str, message: Mapping[str, object]) -> list[str]:
    """The violations of one message's content."""
    role = message.get("role")
    content = message.get("content")
    blocks = json_sequence(content)

    if content is None or content == "" or (blocks is not None and not blocks):
        return [f"{location} ({role}) has empty content; every message needs content."]

    if isinstance(content, str):
        return _text_violations(location, content)

    if blocks is None:
        return [
            f"{location} content must be a string or a list of content blocks, not "
            f"{type(content).__name__}."
        ]

    violations: list[str] = []
    for index, block in enumerate(blocks):
        violations.extend(_block_violations(f"{location}.content[{index}]", role, block))

    return violations


# ---- Blocks ----------------------------------------------------------------------------


def _block_violations(location: str, role: object, block: object) -> list[str]:
    """The violations of one content block."""
    if not isinstance(block, Mapping):
        return [f"{location} is not a content block object."]

    block_type = block.get("type")
    violations: list[str] = []

    if block_type == "text":
        violations.extend(_text_violations(location, block.get("text")))

        if role == "user" and block.get("citations"):
            violations.append(f"{location} is a user text block with citations.")

    elif block_type in USER_ONLY_BLOCK_TYPES and role != "user":
        violations.append(
            f"{location} is a {block_type!r} block in a {role!r} message; document and "
            "image blocks are only allowed in user messages."
        )

    elif block_type == "thinking" and role == "assistant":
        violations.extend(_thinking_violations(location, block))

    elif block_type == "redacted_thinking" and role == "assistant":
        violations.extend(_redacted_thinking_violations(location, block))

    return violations


def _text_violations(location: str, text: object) -> list[str]:
    """Text must be a string with non-whitespace characters."""
    if isinstance(text, str) and text.strip():
        return []

    return [f"{location} has empty text; text content must contain non-whitespace text."]


def _thinking_violations(location: str, block: Mapping[str, object]) -> list[str]:
    """A thinking block must come back exactly as the fake signed it."""
    thinking = block.get("thinking")
    signature = block.get("signature")

    if not isinstance(thinking, str) or not _is_text(signature):
        return [
            f"{location} is a thinking block without a string 'thinking' and a non-empty "
            "string 'signature'; send thinking blocks back exactly as received."
        ]

    if str(signature).startswith(FAKE_SIGNATURE_PREFIX) and signature != fake_signature(thinking):
        return [
            f"{location} is a thinking block whose signature does not match its thinking; "
            "thinking blocks must be sent back unchanged."
        ]

    return []


def _redacted_thinking_violations(location: str, block: Mapping[str, object]) -> list[str]:
    """A redacted thinking block must carry its opaque ``data``."""
    if _is_text(block.get("data")):
        return []

    return [f"{location} is a redacted_thinking block without a non-empty string 'data'."]


def _is_text(value: object) -> bool:
    """A non-empty string."""
    return isinstance(value, str) and bool(value)
