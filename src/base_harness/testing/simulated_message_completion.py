"""Complete a policy's response message with the parts the real API assigns.

Contract
--------
- ``ResponseIdentifierSequence``: thread-safe counters producing ``msg_fake_1``,
  ``msg_fake_2``, ... and ``toolu_fake_1``, ``toolu_fake_2``, ... Each fake server owns
  exactly one, so ids are unique and deterministic within one server, whatever order
  its policies answer in.
- ``complete_simulated_message(message, *, requested_model, identifiers) -> dict``: a
  completed copy of ``message`` ready to send:
  - ``id`` from ``identifiers`` when the message has none;
  - ``model`` set to ``requested_model`` when the message has none;
  - every ``tool_use`` block without an ``id`` gets the next ``toolu_fake_<n>``.
  Explicit ids and models in the message always win. The completed copy is then
  checked by ``validate_simulated_message``.

Errors
------
- ``InvalidSimulationError`` when the completed message is malformed.

Invariants
----------
- The input is never mutated: a script can return the same dict many times and every
  send gets fresh ids, like a real model that never repeats an id.
- No randomness and no hashing: ids depend only on the order of completions.
"""

import threading
from collections.abc import Mapping

from base_harness.testing.simulated_message_validation import validate_simulated_message

# ---- Identifiers ----------------------------------------------------------------------


class ResponseIdentifierSequence:
    """Thread-safe deterministic counters for message ids and tool use ids."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._message_count = 0
        self._tool_use_count = 0

    def next_message_identifier(self) -> str:
        """Return ``msg_fake_<n>``, counting from 1."""
        with self._lock:
            self._message_count += 1
            return f"msg_fake_{self._message_count}"

    def next_tool_use_identifier(self) -> str:
        """Return ``toolu_fake_<n>``, counting from 1."""
        with self._lock:
            self._tool_use_count += 1
            return f"toolu_fake_{self._tool_use_count}"


# ---- Completion ------------------------------------------------------------------------


def complete_simulated_message(
    message: Mapping[str, object],
    *,
    requested_model: str | None,
    identifiers: ResponseIdentifierSequence,
) -> dict[str, object]:
    """Return a completed, validated copy of a simulated response message.

    Args:
        message: The policy's response (builder output or a hand-written dict).
        requested_model: The model id of the request, used when the message has none.
        identifiers: The server's id sequence.

    Returns:
        A new dict with ``id``, ``model`` and every ``tool_use`` id filled in.

    Raises:
        InvalidSimulationError: When the completed message is malformed.
    """
    completed = dict(message)

    if "id" not in completed:
        completed["id"] = identifiers.next_message_identifier()

    if "model" not in completed:
        completed["model"] = requested_model

    content = completed.get("content")
    if isinstance(content, list | tuple):
        completed["content"] = [_completed_block(block, identifiers) for block in content]

    validate_simulated_message(completed)

    return completed


def _completed_block(block: object, identifiers: ResponseIdentifierSequence) -> object:
    """A ``tool_use`` block without an id gets one; other blocks are kept as they are."""
    if not isinstance(block, Mapping):
        return block

    if block.get("type") != "tool_use" or "id" in block:
        return block

    return {"type": "tool_use", "id": identifiers.next_tool_use_identifier(), **block}
