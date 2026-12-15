"""Building blocks for simulated Messages API responses: usage, tool calls, blocks.

Contract
--------
- ``SimulatedUsage``: frozen dataclass ``{input_tokens=25, output_tokens=10,
  cache_creation_input_tokens=0, cache_read_input_tokens=0}``; ``as_wire_dict()``
  returns the Messages API ``usage`` object. Negative counts raise
  ``InvalidSimulationError``.
- ``SimulatedToolCall``: frozen dataclass ``{name, arguments, identifier=None}`` for one
  ``tool_use`` block. ``identifier=None`` lets the server assign the id when it sends
  the response (``toolu_fake_<n>`` from its per-server sequence); an explicit
  identifier is sent unchanged.
- Pure helpers: ``fake_signature(thinking)`` (``"sig_" + sha256(thinking)[:24]``; the
  fake server is the only signer, so its protocol check recomputes it), and the block
  builders ``text_block``, ``thinking_block`` and ``tool_use_block``, each returning a
  fresh Messages API dict.

Invariants
----------
- Everything is deterministic and random-free: the same inputs give the same blocks
  and signatures. ``tool_use_block`` omits ``id`` when the call has none.

This module does not assemble whole messages (see ``simulated_responses``).
"""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass

from base_harness.testing.testing_errors import InvalidSimulationError

SIGNATURE_HASH_LENGTH = 24


# ---- Usage and tool calls -------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SimulatedUsage:
    """Token counts reported by a simulated response."""

    input_tokens: int = 25
    output_tokens: int = 10
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    def __post_init__(self) -> None:
        counts = (
            self.input_tokens,
            self.output_tokens,
            self.cache_creation_input_tokens,
            self.cache_read_input_tokens,
        )
        if any(count < 0 for count in counts):
            raise InvalidSimulationError(f"SimulatedUsage counts must not be negative: {self}.")

    def as_wire_dict(self) -> dict[str, object]:
        """The Messages API ``usage`` object."""
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_creation_input_tokens": self.cache_creation_input_tokens,
            "cache_read_input_tokens": self.cache_read_input_tokens,
        }


@dataclass(frozen=True, slots=True)
class SimulatedToolCall:
    """One tool call the simulated model makes."""

    name: str
    arguments: Mapping[str, object]
    identifier: str | None = None


# ---- Signatures -----------------------------------------------------------------------


def fake_signature(thinking: str) -> str:
    """The deterministic fake signature of a thinking block."""
    digest = hashlib.sha256(thinking.encode("utf-8")).hexdigest()

    return f"sig_{digest[:SIGNATURE_HASH_LENGTH]}"


# ---- Content blocks -------------------------------------------------------------------


def text_block(text: str) -> dict[str, object]:
    """A ``text`` content block."""
    return {"type": "text", "text": text}


def thinking_block(thinking: str) -> dict[str, object]:
    """A ``thinking`` content block with its deterministic fake signature."""
    return {"type": "thinking", "thinking": thinking, "signature": fake_signature(thinking)}


def tool_use_block(call: SimulatedToolCall) -> dict[str, object]:
    """A ``tool_use`` content block for ``call``; no ``id`` unless the call has one."""
    if not call.name:
        raise InvalidSimulationError("SimulatedToolCall name must not be empty.")

    block: dict[str, object] = {"type": "tool_use"}

    if call.identifier is not None:
        block["id"] = call.identifier

    block["name"] = call.name
    block["input"] = dict(call.arguments)

    return block
