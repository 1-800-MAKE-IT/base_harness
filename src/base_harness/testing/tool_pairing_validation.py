"""Validate how ``tool_use`` and ``tool_result`` blocks pair up across turns.

Contract
--------
``find_tool_pairing_violations(turns, declared_tool_names) -> list[str]`` checks merged
turns (see ``conversation_turns``) and returns one readable message per violation:
- every ``tool_use`` id of an assistant turn must be answered by a ``tool_result`` in
  the immediately following turn, which must be a user turn (an assistant turn that
  ends the conversation is refused by ``message_structure_validation``, not here);
- every ``tool_result`` must reference a ``tool_use`` id of the immediately preceding
  assistant turn, and no ``tool_use_id`` may have two results in one user turn;
- in a user turn, no other block may come before a ``tool_result`` block;
- ``tool_use`` ids must be unique across the whole conversation;
- every ``tool_use`` in the history must name a tool in ``declared_tool_names``; with
  no tools declared (an empty set) every ``tool_use`` is reported. ``None`` means the
  names are unknown (a nameless toolset is declared) and skips this rule.

Invariants
----------
- Pure; never raises on odd shapes (missing ids are reported as ``None``).
- Messages name the turn location and the offending id, so a failing agent test says
  exactly which history entry is wrong.

Roles, empty content and request parameters are checked elsewhere.
"""

from collections.abc import Sequence

from base_harness.testing.conversation_turns import ConversationTurn


def find_tool_pairing_violations(
    turns: Sequence[ConversationTurn],
    declared_tool_names: frozenset[str] | None,
) -> list[str]:
    """Return one message per tool pairing violation in ``turns``."""
    violations: list[str] = []
    seen_tool_use_identifiers: set[str] = set()

    for position, turn in enumerate(turns):
        previous_turn = turns[position - 1] if position > 0 else None
        next_turn = turns[position + 1] if position + 1 < len(turns) else None

        if turn.role == "assistant":
            violations.extend(_tool_use_identity_violations(turn, seen_tool_use_identifiers))
            violations.extend(_tool_use_name_violations(turn, declared_tool_names))
            violations.extend(_unanswered_tool_use_violations(turn, next_turn))

        if turn.role == "user":
            violations.extend(_tool_result_order_violations(turn))
            violations.extend(_orphan_tool_result_violations(turn, previous_turn))
            violations.extend(_duplicate_tool_result_violations(turn))

    return violations


# ---- Assistant turns ------------------------------------------------------------------


def _tool_use_identity_violations(turn: ConversationTurn, seen: set[str]) -> list[str]:
    """Duplicate ``tool_use`` ids, across the whole conversation."""
    violations: list[str] = []

    for tool_use in turn.blocks_of_type("tool_use"):
        identifier = str(tool_use.get("id"))
        if identifier in seen:
            violations.append(
                f"{turn.location}: tool_use id {identifier!r} is used more than once in the "
                "conversation; tool_use ids must be unique."
            )
        seen.add(identifier)

    return violations


def _tool_use_name_violations(
    turn: ConversationTurn, declared_tool_names: frozenset[str] | None
) -> list[str]:
    """``tool_use`` blocks naming a tool the request does not declare (when known)."""
    if declared_tool_names is None:
        return []

    return [
        f"{turn.location}: tool_use {tool_use.get('id')!r} calls tool {tool_use.get('name')!r}, "
        "which is not in the request's tools."
        for tool_use in turn.blocks_of_type("tool_use")
        if tool_use.get("name") not in declared_tool_names
    ]


def _unanswered_tool_use_violations(
    turn: ConversationTurn, next_turn: ConversationTurn | None
) -> list[str]:
    """``tool_use`` ids without a ``tool_result`` in the next (user) turn."""
    tool_uses = turn.blocks_of_type("tool_use")
    if not tool_uses or next_turn is None:
        return []

    answered = _tool_result_identifiers(next_turn) if next_turn.role == "user" else set()

    return [
        f"{turn.location}: tool_use {tool_use.get('id')!r} has no matching tool_result in the "
        f"immediately following user message ({next_turn.location})."
        for tool_use in tool_uses
        if str(tool_use.get("id")) not in answered
    ]


# ---- User turns -----------------------------------------------------------------------


def _tool_result_order_violations(turn: ConversationTurn) -> list[str]:
    """A non-``tool_result`` block placed before a ``tool_result`` block."""
    first_other_type: object = None

    for block in turn.blocks:
        block_type = block.get("type")

        if block_type != "tool_result" and first_other_type is None:
            first_other_type = block_type

        if block_type == "tool_result" and first_other_type is not None:
            return [
                f"{turn.location}: a {first_other_type!r} block comes before a tool_result "
                "block; tool_result blocks must come first in a user message."
            ]

    return []


def _orphan_tool_result_violations(
    turn: ConversationTurn, previous_turn: ConversationTurn | None
) -> list[str]:
    """``tool_result`` blocks not answering the preceding assistant turn."""
    if previous_turn is not None and previous_turn.role == "assistant":
        offered = {str(block.get("id")) for block in previous_turn.blocks_of_type("tool_use")}
    else:
        offered = set()

    return [
        f"{turn.location}: tool_result references tool_use_id {result.get('tool_use_id')!r}, "
        "which is not a tool_use in the immediately preceding assistant message."
        for result in turn.blocks_of_type("tool_result")
        if str(result.get("tool_use_id")) not in offered
    ]


def _duplicate_tool_result_violations(turn: ConversationTurn) -> list[str]:
    """A ``tool_use_id`` answered by more than one ``tool_result`` in one user turn."""
    violations: list[str] = []
    seen_identifiers: set[str] = set()

    for result in turn.blocks_of_type("tool_result"):
        identifier = str(result.get("tool_use_id"))
        if identifier in seen_identifiers:
            violations.append(
                f"{turn.location}: tool_use_id {identifier!r} has more than one tool_result; "
                "each tool_use must have exactly one result."
            )
        seen_identifiers.add(identifier)

    return violations


def _tool_result_identifiers(turn: ConversationTurn) -> set[str]:
    """The ``tool_use_id`` of every ``tool_result`` in a turn."""
    return {str(block.get("tool_use_id")) for block in turn.blocks_of_type("tool_result")}
