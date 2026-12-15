"""Check that a simulated response is a well-formed Messages API message.

Contract
--------
``validate_simulated_message(message)`` returns ``None`` for a complete, well-formed
response message and raises ``InvalidSimulationError`` naming the first problem
otherwise. It is the single shape check for simulated responses: the server runs it on
every completed message before sending it, as JSON (``create``) or as a stream (SSE
or AWS eventstream), so every path accepts and refuses exactly the same messages. The
public stream encoders run it too (``message_stream_events``). Required:
- ``type`` is ``"message"``, ``role`` is ``"assistant"``, ``id`` a non-empty string;
- ``content`` is a list of objects, each with a string ``type``;
- ``stop_reason`` and ``stop_sequence`` are strings or null when present;
- ``usage`` is an object with integer ``input_tokens`` and ``output_tokens``;
- per block type: ``text`` has a string ``text`` and, when present and not null,
  ``citations`` is a list of objects; ``thinking`` has string ``thinking`` and
  ``signature``; ``redacted_thinking`` has a string ``data``; ``tool_use`` and
  ``server_tool_use`` have non-empty string ``id`` and ``name`` and an object ``input``.
  Other block types only need their ``type``.

Invariants
----------
- Pure; never mutates the message. ``model`` is not checked (the server fills it in).

This module does not complete messages (see ``simulated_message_completion``).
"""

from collections.abc import Mapping
from typing import NoReturn

from base_harness.testing.testing_errors import InvalidSimulationError

TOOL_INPUT_BLOCK_TYPES = ("tool_use", "server_tool_use")
OPTIONAL_TEXT_FIELDS = ("stop_reason", "stop_sequence")


# ---- Message ---------------------------------------------------------------------------


def validate_simulated_message(message: Mapping[str, object]) -> None:
    """Raise ``InvalidSimulationError`` unless ``message`` is a well-formed response."""
    if message.get("type") != "message" or message.get("role") != "assistant":
        _fail("the message", "needs type 'message' and role 'assistant'")

    _require_text(message, "id", "the message")

    for field in OPTIONAL_TEXT_FIELDS:
        value = message.get(field)
        if value is not None and not isinstance(value, str):
            _fail("the message", f"has a non-string {field!r}: {value!r}")

    usage = message.get("usage")
    if not isinstance(usage, Mapping) or not all(
        _is_integer(usage.get(count)) for count in ("input_tokens", "output_tokens")
    ):
        _fail("the message", "needs a 'usage' object with integer input and output tokens")

    content = message.get("content")
    if not isinstance(content, list | tuple):
        _fail("the message", "needs a 'content' list of blocks")

    for index, block in enumerate(content):
        _validate_block(block, f"content[{index}]")


# ---- Content blocks --------------------------------------------------------------------


def _validate_block(block: object, location: str) -> None:
    """Check one content block of the message."""
    if not isinstance(block, Mapping) or not isinstance(block.get("type"), str):
        _fail(location, f"must be an object with a string 'type', got {block!r}")

    block_type = block["type"]

    if block_type == "text":
        _require_string(block, "text", location)
        citations = block.get("citations")
        if citations is not None and not (
            isinstance(citations, list | tuple)
            and all(isinstance(citation, Mapping) for citation in citations)
        ):
            _fail(location, "has 'citations' that are not a list of objects")

    elif block_type == "thinking":
        _require_string(block, "thinking", location)
        _require_string(block, "signature", location)

    elif block_type == "redacted_thinking":
        _require_string(block, "data", location)

    elif block_type in TOOL_INPUT_BLOCK_TYPES:
        _require_text(block, "id", location)
        _require_text(block, "name", location)
        if not isinstance(block.get("input"), Mapping):
            _fail(location, f"({block_type}) needs an object 'input'")


# ---- Field checks ----------------------------------------------------------------------


def _require_string(container: Mapping[str, object], key: str, location: str) -> None:
    """``container[key]`` must be a string (possibly empty)."""
    if not isinstance(container.get(key), str):
        _fail(location, f"needs a string {key!r}")


def _require_text(container: Mapping[str, object], key: str, location: str) -> None:
    """``container[key]`` must be a non-empty string."""
    value = container.get(key)
    if not isinstance(value, str) or not value:
        _fail(location, f"needs a non-empty string {key!r}")


def _is_integer(value: object) -> bool:
    """A JSON integer (booleans excluded)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _fail(location: str, problem: str) -> NoReturn:
    """Raise the error for one malformed part of a simulated response."""
    raise InvalidSimulationError(f"Invalid simulated response: {location} {problem}.")
