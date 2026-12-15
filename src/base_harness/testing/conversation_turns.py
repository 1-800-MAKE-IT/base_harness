"""Group a Messages API ``messages`` list into turns, as the real API does.

Contract
--------
- ``json_sequence(value)``: a JSON array (list, or tuple once frozen) as a sequence,
  else ``None``. ``json_objects(value)``: the object entries of a JSON array, ``()``
  for anything else.
- ``message_content_blocks(message) -> tuple[Mapping, ...]``: the content blocks of one
  message. String content becomes one ``text`` block (none for an empty string);
  non-object entries are skipped; missing or malformed content gives ``()``.
- ``ConversationTurn``: frozen dataclass ``{role, first_index, last_index, blocks}``
  for a run of consecutive messages with the same role. ``location`` names it for
  error messages (``messages[3]`` or ``messages[3..4]``). ``blocks_of_type(type)``
  filters its blocks.
- ``merge_into_turns(messages) -> tuple[ConversationTurn, ...]``: merges consecutive
  same-role messages into one turn, concatenating their blocks in order. The real API
  combines consecutive turns the same way, so tool pairing rules apply to merged turns.

Invariants
----------
- Pure functions over plain or deep-frozen JSON (lists or tuples, dicts or read-only
  mappings); nothing is mutated. Entries that are not objects are skipped.

This module does not decide what is valid (see ``messages_protocol_validation``).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

# ---- Turn value ------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ConversationTurn:
    """Consecutive messages of one role, merged as the API merges them."""

    role: str
    first_index: int
    last_index: int
    blocks: tuple[Mapping[str, object], ...]

    @property
    def location(self) -> str:
        """Where the turn sits in ``messages``, for error messages."""
        if self.first_index == self.last_index:
            return f"messages[{self.first_index}]"

        return f"messages[{self.first_index}..{self.last_index}]"

    def blocks_of_type(self, block_type: str) -> tuple[Mapping[str, object], ...]:
        """The blocks of this turn whose ``type`` is ``block_type``."""
        return tuple(block for block in self.blocks if block.get("type") == block_type)


# ---- JSON shape helpers ----------------------------------------------------------------


def json_sequence(value: object) -> Sequence[object] | None:
    """A JSON array as a sequence (list or frozen tuple), else ``None``."""
    if isinstance(value, list | tuple):
        return value

    return None


def json_objects(value: object) -> tuple[Mapping[str, object], ...]:
    """The object entries of a JSON array; ``()`` for anything else."""
    entries = json_sequence(value)
    if entries is None:
        return ()

    return tuple(entry for entry in entries if isinstance(entry, Mapping))


def message_content_blocks(message: Mapping[str, object]) -> tuple[Mapping[str, object], ...]:
    """The content blocks of a message; string content becomes one text block."""
    content = message.get("content")

    if isinstance(content, str):
        return ({"type": "text", "text": content},) if content else ()

    blocks = json_sequence(content)
    if blocks is None:
        return ()

    return tuple(block for block in blocks if isinstance(block, Mapping))


# ---- Merging ---------------------------------------------------------------------------


def merge_into_turns(messages: Sequence[Mapping[str, object]]) -> tuple[ConversationTurn, ...]:
    """Merge consecutive same-role messages into turns."""
    turns: list[ConversationTurn] = []

    for index, message in enumerate(messages):
        role = str(message.get("role"))
        blocks = message_content_blocks(message)

        if turns and turns[-1].role == role:
            previous = turns[-1]
            turns[-1] = ConversationTurn(
                role=role,
                first_index=previous.first_index,
                last_index=index,
                blocks=(*previous.blocks, *blocks),
            )
            continue

        turns.append(
            ConversationTurn(role=role, first_index=index, last_index=index, blocks=blocks)
        )

    return tuple(turns)
