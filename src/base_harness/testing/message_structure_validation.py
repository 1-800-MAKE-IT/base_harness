"""Validate the role sequence of a Messages API ``messages`` list.

Contract
--------
``find_structure_violations(messages) -> list[str]`` takes the message objects in
order and returns one readable message per violation:
- ``messages`` must not be empty, and ``messages[0]`` must have role ``user``; a
  ``system`` message there gets its own message (the system prompt belongs in the
  top-level ``system`` field);
- every role must be ``user``, ``assistant`` or ``system``;
- a mid-conversation ``system`` message must come right after a ``user`` message, and
  must be the last message or be followed by an ``assistant`` message (the fake is
  stricter than the real API here: it does not allow one after an assistant turn
  that ends in server tool use);
- the last message must not be an ``assistant`` message: assistant prefill is
  refused by every current model, so the conversation must end with a ``user``
  message (or a correctly placed ``system`` message).

Invariants
----------
- Consecutive ``user`` or ``assistant`` messages are legal (the API merges them).
- Pure; never raises on odd shapes.

Content blocks are checked in ``content_block_validation`` and tool pairing in
``tool_pairing_validation``.
"""

from collections.abc import Mapping, Sequence

ALLOWED_ROLES = ("user", "assistant", "system")


# ---- Rules -----------------------------------------------------------------------------


def find_structure_violations(messages: Sequence[Mapping[str, object]]) -> list[str]:
    """Return one message per role-sequence violation."""
    if not messages:
        return ["'messages' is empty; the first message must have role 'user'."]

    roles = tuple(message.get("role") for message in messages)
    violations = _first_message_violations(roles[0])

    for index, role in enumerate(roles):
        if role not in ALLOWED_ROLES:
            violations.append(
                f"messages[{index}] has invalid role {role!r}; allowed roles are "
                "'user', 'assistant' and 'system'."
            )
        elif role == "system" and index > 0:
            violations.extend(_system_placement_violations(roles, index))

    last_index = len(roles) - 1
    if roles[last_index] == "assistant":
        violations.append(
            f"messages[{last_index}] is an assistant message at the end of the conversation; "
            "assistant prefill is not supported, so the last message must be a user message."
        )

    return violations


def _first_message_violations(first_role: object) -> list[str]:
    """``messages[0]`` must be a user message."""
    if first_role == "system":
        return [
            "messages[0] is a system message; system-role messages are only allowed "
            "mid-conversation. Put the system prompt in the top-level 'system' field."
        ]

    if first_role != "user":
        return [f"messages[0] has role {first_role!r}; the first message must be 'user'."]

    return []


def _system_placement_violations(roles: Sequence[object], index: int) -> list[str]:
    """Placement rules of the mid-conversation system message at ``index``."""
    violations: list[str] = []
    previous_role = roles[index - 1]

    if previous_role != "user":
        violations.append(
            f"messages[{index}] is a system message after a {previous_role!r} message; a "
            "mid-conversation system message must come right after a user message."
        )

    if index + 1 < len(roles) and roles[index + 1] != "assistant":
        violations.append(
            f"messages[{index}] is a system message followed by a {roles[index + 1]!r} "
            "message; it must be the last message or be followed by an assistant message."
        )

    return violations
