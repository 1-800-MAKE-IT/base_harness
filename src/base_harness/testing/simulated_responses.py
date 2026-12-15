"""Pure builders for simulated Messages API response dicts.

Contract
--------
Each builder returns a fresh ``dict`` shaped like the JSON a real Messages API call
returns (``type="message"``, ``role="assistant"``, ``content``, ``stop_reason``,
``stop_sequence``, ``usage``) but without the server-assigned parts: no message ``id``,
no ``tool_use`` ids unless a ``SimulatedToolCall`` names one, and no ``model`` unless
``model`` is given. The fake server completes every response it sends
(``simulated_message_completion``): ``msg_fake_<n>`` and ``toolu_fake_<n>`` ids from
one per-server sequence, and the requested model. So the same builder output can be
sent many times (a model repeating a call) without ever repeating an id.

- ``text_response(text, *, model=None, stop_reason="end_turn", usage=None,
  thinking=None)``: optional thinking block, then one text block.
- ``tool_use_response(calls, *, model=None, text=None, thinking=None, usage=None)``:
  optional thinking and text blocks, then one ``tool_use`` block per call;
  ``stop_reason="tool_use"``.
- ``refusal_response(*, model=None, category="cyber", explanation=...)``: no content,
  ``stop_reason="refusal"`` and ``stop_details={"type": "refusal", ...}``.
- ``truncated_response(*, model=None, partial_text, usage=None)``: one text block,
  ``stop_reason="max_tokens"``.

``usage=None`` means ``SimulatedUsage()``.

Errors
------
- ``InvalidSimulationError`` when ``tool_use_response`` gets no calls or a call has no
  name, or when usage counts are negative.

This module does no I/O, assigns no ids and does not encode SSE.
"""

from collections.abc import Sequence
from typing import Literal

from base_harness.testing.simulated_content import (
    SimulatedToolCall,
    SimulatedUsage,
    text_block,
    thinking_block,
    tool_use_block,
)
from base_harness.testing.testing_errors import InvalidSimulationError

type StopReason = Literal[
    "end_turn",
    "max_tokens",
    "stop_sequence",
    "tool_use",
    "pause_turn",
    "refusal",
    "model_context_window_exceeded",
]

DEFAULT_REFUSAL_EXPLANATION = "The simulated model declined to answer this request."


# ---- Public builders ------------------------------------------------------------------


def text_response(
    text: str,
    *,
    model: str | None = None,
    stop_reason: StopReason = "end_turn",
    usage: SimulatedUsage | None = None,
    thinking: str | None = None,
) -> dict[str, object]:
    """A response holding an optional thinking block and one text block."""
    content = _leading_blocks(thinking=thinking, text=text)

    return _assemble_message(content, model, stop_reason, usage)


def tool_use_response(
    calls: Sequence[SimulatedToolCall],
    *,
    model: str | None = None,
    text: str | None = None,
    thinking: str | None = None,
    usage: SimulatedUsage | None = None,
) -> dict[str, object]:
    """A response that ends with one ``tool_use`` block per call."""
    if not calls:
        raise InvalidSimulationError("tool_use_response needs at least one SimulatedToolCall.")

    content = _leading_blocks(thinking=thinking, text=text)

    for call in calls:
        content.append(tool_use_block(call))

    return _assemble_message(content, model, "tool_use", usage)


def refusal_response(
    *,
    model: str | None = None,
    category: str | None = "cyber",
    explanation: str | None = DEFAULT_REFUSAL_EXPLANATION,
) -> dict[str, object]:
    """A response where the model refused: empty content and ``stop_details``."""
    message = _assemble_message([], model, "refusal", None)
    message["stop_details"] = {
        "type": "refusal",
        "category": category,
        "explanation": explanation,
    }

    return message


def truncated_response(
    *,
    model: str | None = None,
    partial_text: str,
    usage: SimulatedUsage | None = None,
) -> dict[str, object]:
    """A response cut off at ``max_tokens`` after ``partial_text``."""
    return _assemble_message([text_block(partial_text)], model, "max_tokens", usage)


# ---- Assembly -------------------------------------------------------------------------


def _leading_blocks(*, thinking: str | None, text: str | None) -> list[dict[str, object]]:
    """The optional thinking block followed by the optional text block."""
    blocks: list[dict[str, object]] = []

    if thinking is not None:
        blocks.append(thinking_block(thinking))

    if text is not None:
        blocks.append(text_block(text))

    return blocks


def _assemble_message(
    content: list[dict[str, object]],
    model: str | None,
    stop_reason: StopReason,
    usage: SimulatedUsage | None,
) -> dict[str, object]:
    """Wrap content blocks into a Messages API response dict without server ids."""
    message: dict[str, object] = {"type": "message", "role": "assistant"}

    if model is not None:
        message["model"] = model

    message["content"] = content
    message["stop_reason"] = stop_reason
    message["stop_sequence"] = None
    message["usage"] = (usage if usage is not None else SimulatedUsage()).as_wire_dict()

    return message
