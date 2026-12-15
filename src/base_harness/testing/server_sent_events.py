"""Frame a complete Messages API response as the equivalent Server-Sent Events byte stream.

Contract
--------
- ``encode_message_as_event_frames(message) -> tuple[bytes, ...]``: one SSE frame per
  event of ``message_stream_events(message)`` (an ``event: <type>`` line, a
  ``data: <compact json>`` line, a blank line), in order. This is how the ``anthropic``
  and ``bedrock_mantle`` surfaces stream.
- ``encode_message_as_events(message) -> bytes``: the frames joined.

What the events contain (which fields start empty and which deltas rebuild them) is
defined in ``message_stream_events``; the SDK's ``get_final_message()`` equals the
``create()`` response field for field.

Errors
------
- ``InvalidSimulationError`` when the message fails ``validate_simulated_message``.

Invariants
----------
- Deterministic: the same message always encodes to the same bytes. No I/O.
"""

from collections.abc import Mapping

from base_harness.testing.message_stream_events import StreamEvent, message_stream_events
from base_harness.testing.wire_json import encode_wire_json

# ---- Public encoders ------------------------------------------------------------------


def encode_message_as_event_frames(message: Mapping[str, object]) -> tuple[bytes, ...]:
    """Encode a complete response dict as SSE frames, one per event."""
    return tuple(_frame(event) for event in message_stream_events(message))


def encode_message_as_events(message: Mapping[str, object]) -> bytes:
    """Encode a complete response dict as one SSE byte stream."""
    return b"".join(encode_message_as_event_frames(message))


# ---- Framing ---------------------------------------------------------------------------


def _frame(event: StreamEvent) -> bytes:
    """One SSE frame, named after the event's ``type``."""
    return f"event: {event['type']}\ndata: {encode_wire_json(event)}\n\n".encode()
