"""Enforce the Messages API protocol on request bodies, like the real API does.

Contract
--------
``find_protocol_violations(body) -> tuple[str, ...]`` returns one readable message per
violation (``()`` for a valid body). It applies to ``messages`` and ``count_tokens``
bodies alike, on every surface (``claude_surfaces``). It checks that
``messages`` is a list of message objects (non-objects are reported and skipped), then
combines the rule modules, in this order:
1. ``request_parameter_validation``: removed sampling parameters, forced
   ``tool_choice``, non-adaptive ``thinking``, invalid or duplicate tool names;
2. ``cache_marker_validation``: more than 4 ``cache_control`` markers, a 1-hour TTL
   after a 5-minute one;
3. ``message_structure_validation``: first message ``user``, allowed roles,
   mid-conversation ``system`` placement, no trailing assistant message (no prefill);
4. ``content_block_validation``: empty or malformed content, empty text, user-only
   blocks in assistant messages, thinking signatures, redacted thinking data;
5. ``tool_pairing_validation`` on merged turns (``conversation_turns``): unanswered
   ``tool_use``, orphan or duplicate ``tool_result``, blocks before a ``tool_result``,
   duplicate ``tool_use`` ids, ``tool_use`` of undeclared tools.

Invariants
----------
- Consecutive same-role messages are legal (the API merges them) and never flagged.
- Pure and deterministic: violations come in the stable order above. Never raises on
  malformed shapes; it reports them.

This module does not produce HTTP replies; the exchange turns violations into a 400.
"""

from collections.abc import Mapping, Sequence

from base_harness.testing.cache_marker_validation import find_cache_marker_violations
from base_harness.testing.content_block_validation import find_content_violations
from base_harness.testing.conversation_turns import json_sequence, merge_into_turns
from base_harness.testing.message_structure_validation import find_structure_violations
from base_harness.testing.request_parameter_validation import (
    declared_tool_names,
    find_parameter_violations,
)
from base_harness.testing.tool_pairing_validation import find_tool_pairing_violations

# ---- Entry point ----------------------------------------------------------------------


def find_protocol_violations(body: Mapping[str, object]) -> tuple[str, ...]:
    """Return one readable message per protocol violation in ``body``.

    Args:
        body: A parsed Messages API request body (plain or deep-frozen JSON).

    Returns:
        The violations, in a stable order; empty when the body is valid.
    """
    violations = find_parameter_violations(body)
    violations.extend(find_cache_marker_violations(body))

    raw_messages = json_sequence(body.get("messages"))
    if raw_messages is None:
        violations.append("'messages' must be a list of message objects.")
        return tuple(violations)

    messages = _message_objects(raw_messages, violations)

    violations.extend(find_structure_violations(messages))
    violations.extend(find_content_violations(messages))

    turns = merge_into_turns(messages)
    violations.extend(find_tool_pairing_violations(turns, declared_tool_names(body)))

    return tuple(violations)


# ---- Messages list --------------------------------------------------------------------


def _message_objects(
    raw_messages: Sequence[object], violations: list[str]
) -> list[Mapping[str, object]]:
    """The message objects of ``messages``; each non-object entry is reported and skipped."""
    messages: list[Mapping[str, object]] = []

    for index, message in enumerate(raw_messages):
        if not isinstance(message, Mapping):
            violations.append(f"messages[{index}] is not a message object.")
            continue

        messages.append(message)

    return messages
