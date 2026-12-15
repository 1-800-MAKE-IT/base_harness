"""The Messages API stream events that rebuild a complete response, independent of framing.

Contract
--------
- ``message_stream_events(message) -> tuple[dict[str, object], ...]``: the event
  payloads, in order; each payload's ``type`` is its event name:
  ``message_start`` (the message without stop fields, with empty ``content``, null
  ``stop_reason``/``stop_sequence`` and usage whose ``output_tokens`` is 1), ``ping``,
  then per content block ``content_block_start``, its deltas and
  ``content_block_stop``, then ``message_delta`` (stop reason, stop sequence,
  ``stop_details`` when present, ``usage.output_tokens``) and ``message_stop``.

The same events are framed as SSE (``server_sent_events``) for the ``anthropic`` and
``bedrock_mantle`` surfaces and as AWS eventstream chunks (``aws_event_stream``) for
``bedrock_runtime``, so every surface streams the same message.

The message must be complete (ids included; the server completes messages first) and
pass ``validate_simulated_message``. Encoding is generic over block fields: the start
block is the block minus its streamed fields, so every other field (``id``, ``name``,
``caller``, ``cache_control``, unknown future fields, ...) arrives unchanged, and the
SDK's ``get_final_message()`` equals the ``create()`` response field for field.
Streamed fields:
- ``text``: ``text`` starts empty and arrives in two ``text_delta``s (one for a single
  character, none for empty text); a non-empty ``citations`` list arrives as one
  ``citations_delta`` per citation (any other ``citations`` value stays in the start).
- ``thinking``: ``thinking`` and ``signature`` start empty; the thinking arrives in two
  ``thinking_delta``s, then one ``signature_delta`` carries the signature.
- ``tool_use`` and ``server_tool_use``: ``input`` starts as ``{}``; its compact JSON
  arrives in two ``input_json_delta`` chunks split at the middle.
- Any other block type (for example ``redacted_thinking``) is sent whole.

Errors
------
- ``InvalidSimulationError`` when the message fails ``validate_simulated_message``.

Invariants
----------
- Deterministic: the same message always gives the same events. No I/O.
"""

from collections.abc import Collection, Mapping, Sequence
from typing import cast

from base_harness.testing.simulated_message_validation import (
    TOOL_INPUT_BLOCK_TYPES,
    validate_simulated_message,
)
from base_harness.testing.wire_json import encode_wire_json

MESSAGE_STOP_FIELDS = ("stop_reason", "stop_sequence", "stop_details")

type StreamEvent = dict[str, object]
type StreamedParts = tuple[dict[str, object], list[dict[str, object]]]


# ---- The event sequence -------------------------------------------------------------------


def message_stream_events(message: Mapping[str, object]) -> tuple[StreamEvent, ...]:
    """The stream events that rebuild a complete response dict, in order."""
    validate_simulated_message(message)

    usage = cast(Mapping[str, object], message["usage"])
    blocks = cast(Sequence[Mapping[str, object]], message["content"])

    start_message = {key: value for key, value in message.items() if key not in MESSAGE_STOP_FIELDS}
    start_message.update(content=[], stop_reason=None, stop_sequence=None)
    start_message["usage"] = {**usage, "output_tokens": 1}

    events: list[StreamEvent] = [
        {"type": "message_start", "message": start_message},
        {"type": "ping"},
    ]

    for index, block in enumerate(blocks):
        events.extend(_content_block_events(index, block))

    message_delta: dict[str, object] = {
        "stop_reason": message.get("stop_reason"),
        "stop_sequence": message.get("stop_sequence"),
    }
    if message.get("stop_details") is not None:
        message_delta["stop_details"] = message["stop_details"]

    final_usage = {"output_tokens": usage["output_tokens"]}
    events.append({"type": "message_delta", "delta": message_delta, "usage": final_usage})
    events.append({"type": "message_stop"})

    return tuple(events)


# ---- Content blocks -------------------------------------------------------------------


def _content_block_events(index: int, block: Mapping[str, object]) -> list[StreamEvent]:
    """The start, delta and stop events of one content block."""
    start_block, deltas = _streamed_parts(block)

    events: list[StreamEvent] = [
        {"type": "content_block_start", "index": index, "content_block": start_block}
    ]
    events.extend(
        {"type": "content_block_delta", "index": index, "delta": delta} for delta in deltas
    )
    events.append({"type": "content_block_stop", "index": index})

    return events


def _streamed_parts(block: Mapping[str, object]) -> StreamedParts:
    """The start block and the deltas that rebuild ``block`` exactly."""
    block_type = block["type"]
    start_block: dict[str, object]
    deltas: list[dict[str, object]]

    if block_type == "text":
        citations = block.get("citations")
        streamed_citations = cast(Sequence[object], citations) if citations else ()
        start_block = _without(block, ("text", "citations") if streamed_citations else ("text",))
        start_block["text"] = ""
        deltas = [{"type": "citations_delta", "citation": item} for item in streamed_citations]
        deltas.extend({"type": "text_delta", "text": piece} for piece in _halves(block["text"]))
        return start_block, deltas

    if block_type == "thinking":
        start_block = _without(block, ("thinking", "signature"))
        start_block.update(thinking="", signature="")
        deltas = [
            {"type": "thinking_delta", "thinking": piece} for piece in _halves(block["thinking"])
        ]
        deltas.append({"type": "signature_delta", "signature": block["signature"]})
        return start_block, deltas

    if block_type in TOOL_INPUT_BLOCK_TYPES:
        start_block = _without(block, ("input",))
        start_block["input"] = {}
        input_json = encode_wire_json(block["input"])
        deltas = [
            {"type": "input_json_delta", "partial_json": piece} for piece in _halves(input_json)
        ]
        return start_block, deltas

    return dict(block), []


def _without(block: Mapping[str, object], streamed_fields: Collection[str]) -> dict[str, object]:
    """A copy of ``block`` without its streamed fields."""
    return {key: value for key, value in block.items() if key not in streamed_fields}


def _halves(value: object) -> tuple[str, ...]:
    """Split validated text into two halves; shorter texts give one piece or none."""
    text = str(value)
    if len(text) <= 1:
        return (text,) if text else ()

    middle = len(text) // 2

    return (text[:middle], text[middle:])
