"""Frame a complete Messages API response as an AWS eventstream, as bedrock-runtime streams.

Contract
--------
- ``encode_message_as_event_stream_frames(message) -> tuple[bytes, ...]``: one binary
  frame per event of ``message_stream_events(message)``, exactly as
  ``InvokeModelWithResponseStream`` sends them: an ``event`` message whose
  ``:event-type`` is ``chunk``, whose ``:content-type`` is ``application/json``, and
  whose payload is the JSON object ``{"bytes": "<base64 of the compact event JSON>"}``.
- ``encode_event_stream_frame(headers, payload) -> bytes``: one binary frame, all
  integers big-endian:
  1. prelude: total frame length (uint32), headers length (uint32), then the CRC32 of
     those 8 bytes (uint32);
  2. headers, each: name length (uint8), name (UTF-8), value type ``7`` (string), value
     length (uint16), value (UTF-8);
  3. the payload bytes;
  4. the CRC32 of every byte before it (uint32).

The layout matches ``botocore.eventstream.EventStreamBuffer``, which the SDK's
``AWSEventStreamDecoder`` (``anthropic/lib/bedrock/_stream_decoder.py``) uses to decode
the stream before parsing each chunk with the ``bedrock-runtime`` ``ResponseStream``
shape.

Errors
------
- ``InvalidSimulationError`` when a header name exceeds 255 UTF-8 bytes or a value
  exceeds 65535, which the format cannot express; and when the message fails
  ``validate_simulated_message``.

Invariants
----------
- Standard library only (``struct``, ``zlib.crc32``, ``base64``). Deterministic. No I/O.
"""

import base64
import struct
import zlib
from collections.abc import Mapping, Sequence

from base_harness.testing.message_stream_events import message_stream_events
from base_harness.testing.testing_errors import InvalidSimulationError
from base_harness.testing.wire_json import encode_wire_json

PRELUDE_FORMAT = "!II"
CHECKSUM_FORMAT = "!I"
PRELUDE_LENGTH = 12
CHECKSUM_LENGTH = 4
STRING_VALUE_TYPE = 7
MAXIMUM_HEADER_NAME_BYTES = 255
MAXIMUM_HEADER_VALUE_BYTES = 65535

CHUNK_EVENT_HEADERS = (
    (":event-type", "chunk"),
    (":content-type", "application/json"),
    (":message-type", "event"),
)


# ---- Messages ------------------------------------------------------------------------------


def encode_message_as_event_stream_frames(message: Mapping[str, object]) -> tuple[bytes, ...]:
    """Encode a complete response dict as eventstream ``chunk`` frames, one per event."""
    frames = []

    for event in message_stream_events(message):
        event_bytes = encode_wire_json(event).encode("utf-8")
        chunk = {"bytes": base64.b64encode(event_bytes).decode("ascii")}
        frames.append(
            encode_event_stream_frame(CHUNK_EVENT_HEADERS, encode_wire_json(chunk).encode())
        )

    return tuple(frames)


# ---- Binary framing ------------------------------------------------------------------------


def encode_event_stream_frame(headers: Sequence[tuple[str, str]], payload: bytes) -> bytes:
    """One eventstream frame with string-valued ``headers`` and ``payload``.

    Args:
        headers: The ``(name, value)`` header pairs, in order.
        payload: The frame payload.

    Returns:
        The frame bytes, checksums included.
    """
    encoded_headers = b"".join(_encode_header(name, value) for name, value in headers)
    total_length = PRELUDE_LENGTH + len(encoded_headers) + len(payload) + CHECKSUM_LENGTH

    lengths = struct.pack(PRELUDE_FORMAT, total_length, len(encoded_headers))
    prelude = lengths + _checksum(lengths)
    frame_without_checksum = prelude + encoded_headers + payload

    return frame_without_checksum + _checksum(frame_without_checksum)


def _encode_header(name: str, value: str) -> bytes:
    """One string-valued header."""
    name_bytes = name.encode("utf-8")
    value_bytes = value.encode("utf-8")

    if len(name_bytes) > MAXIMUM_HEADER_NAME_BYTES:
        raise InvalidSimulationError(f"Eventstream header name too long: {name[:40]!r}...")

    if len(value_bytes) > MAXIMUM_HEADER_VALUE_BYTES:
        raise InvalidSimulationError(f"Eventstream header {name!r} has a value over 65535 bytes.")

    return (
        struct.pack("!B", len(name_bytes))
        + name_bytes
        + struct.pack("!BH", STRING_VALUE_TYPE, len(value_bytes))
        + value_bytes
    )


def _checksum(data: bytes) -> bytes:
    """The big-endian CRC32 of ``data``."""
    return struct.pack(CHECKSUM_FORMAT, zlib.crc32(data) & 0xFFFFFFFF)
