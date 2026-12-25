"""The Messages stream events that rebuild a complete message, and their SSE framing.

Contract
--------
- ``stream_events(message) -> tuple[dict, ...]``: the stream event payloads, in order;
  each payload's ``type`` is its event name:
  1. ``message_start``: the message with empty ``content``, no stop reason yet, and its
     input usage (``output_tokens`` 0);
  2. per content block: ``content_block_start`` (the block with its streamed fields
     empty), one delta and ``content_block_stop``. The delta is ``text_delta`` for
     text, ``input_json_delta`` with ``json.dumps(input)`` for ``tool_use``, and
     ``thinking_delta`` then ``signature_delta`` for thinking;
  3. ``message_delta`` (the stop reason and the output usage) and ``message_stop``.
- ``compact_json(value) -> str``: compact JSON with raw characters, as the API sends it.
- ``server_sent_events(message) -> bytes``: each event framed as an
  ``event: <type>`` line, a ``data: <compact json>`` line and a blank line, as the
  ANTHROPIC and BEDROCK_MANTLE surfaces stream. ``aws_event_stream`` frames the same
  events for BEDROCK_RUNTIME.

The SDK's ``messages.stream(...).get_final_message()`` rebuilds exactly the message.

Errors
------
- ``InvalidSimulationError`` for a block type other than text, ``tool_use`` and
  thinking, which this encoder cannot stream.

Invariants
----------
- Deterministic and pure: the same message always gives the same events. No I/O.
"""

import json
from collections.abc import Mapping
from typing import cast

from base_harness.testing.testing_errors import InvalidSimulationError

# ---- The event sequence -----------------------------------------------------------------


def stream_events(message: Mapping[str, object]) -> tuple[dict[str, object], ...]:
    """The stream events that rebuild ``message``, in order."""
    usage = cast(Mapping[str, int], message["usage"])
    blocks = cast(list[Mapping[str, object]], message["content"])

    start_message = {**message, "content": [], "stop_reason": None}
    start_message["usage"] = {**usage, "output_tokens": 0}

    events: list[dict[str, object]] = [{"type": "message_start", "message": start_message}]

    for index, block in enumerate(blocks):
        events.extend(_content_block_events(index, block))

    events.append(
        {
            "type": "message_delta",
            "delta": {
                "stop_reason": message["stop_reason"],
                "stop_sequence": message["stop_sequence"],
            },
            "usage": {"output_tokens": usage["output_tokens"]},
        }
    )
    events.append({"type": "message_stop"})

    return tuple(events)


def compact_json(value: object) -> str:
    """``value`` as the API writes JSON: compact, with raw (not escaped) characters."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


def server_sent_events(message: Mapping[str, object]) -> bytes:
    """The stream events of ``message`` as one Server-Sent Events byte stream."""
    frames = [
        f"event: {event['type']}\ndata: {compact_json(event)}\n\n"
        for event in stream_events(message)
    ]

    return "".join(frames).encode("utf-8")


# ---- Content blocks ---------------------------------------------------------------------


def _content_block_events(index: int, block: Mapping[str, object]) -> list[dict[str, object]]:
    """The start, delta and stop events of one content block."""
    start_block, deltas = _streamed_parts(block)

    events: list[dict[str, object]] = [
        {"type": "content_block_start", "index": index, "content_block": start_block}
    ]

    for delta in deltas:
        events.append({"type": "content_block_delta", "index": index, "delta": delta})

    events.append({"type": "content_block_stop", "index": index})

    return events


def _streamed_parts(
    block: Mapping[str, object],
) -> tuple[dict[str, object], list[dict[str, object]]]:
    """The start block (streamed fields empty) and the deltas that fill it back in."""
    block_type = block["type"]

    if block_type == "text":
        return {**block, "text": ""}, [{"type": "text_delta", "text": block["text"]}]

    if block_type == "tool_use":
        input_json = json.dumps(block["input"], ensure_ascii=False)
        return {**block, "input": {}}, [{"type": "input_json_delta", "partial_json": input_json}]

    if block_type == "thinking":
        deltas: list[dict[str, object]] = [
            {"type": "thinking_delta", "thinking": block["thinking"]},
            {"type": "signature_delta", "signature": block["signature"]},
        ]
        return {**block, "thinking": "", "signature": ""}, deltas

    raise InvalidSimulationError(f"Cannot stream a {block_type!r} content block.")
