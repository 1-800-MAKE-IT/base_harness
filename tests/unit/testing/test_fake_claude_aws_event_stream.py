"""Unit tests for ``aws_event_stream``, with botocore and the SDK decoder as the oracles.

Contract under test
-------------------
- ``encode_event_stream_frame`` writes the AWS eventstream layout: big-endian total and
  headers lengths, a prelude CRC32, string headers (type 7), the payload and a CRC32 of
  everything before it. botocore's ``EventStreamBuffer`` (which validates both
  checksums) decodes it back to the same headers and payload, also when the bytes
  arrive split at arbitrary points and several frames are concatenated.
- ``encode_message_as_event_stream_frames`` sends one ``chunk`` event per stream event,
  with the ``:event-type``, ``:content-type`` and ``:message-type`` headers and a
  ``{"bytes": base64}`` payload; the SDK's ``AWSEventStreamDecoder`` turns them into
  exactly the events the SSE encoder sends for the same message.
- Header names over 255 bytes and values over 65535 bytes are refused.

These tests are pure: no server, no HTTP.
"""

import base64
import json
import struct
import zlib

import pytest
from anthropic.lib.bedrock._stream_decoder import AWSEventStreamDecoder
from botocore.eventstream import (  # type: ignore[import-untyped]
    EventStreamBuffer,
    EventStreamMessage,
)

from base_harness.testing import (
    InvalidSimulationError,
    SimulatedToolCall,
    encode_message_as_event_frames,
    tool_use_response,
)
from base_harness.testing.aws_event_stream import (
    encode_event_stream_frame,
    encode_message_as_event_stream_frames,
)
from base_harness.testing.simulated_message_completion import (
    ResponseIdentifierSequence,
    complete_simulated_message,
)


def complete_message() -> dict[str, object]:
    calls = [SimulatedToolCall(name="get_weather", arguments={"city": "Zürich"})]
    response = tool_use_response(calls, text="Checking.", thinking="One tool.")

    return dict(
        complete_simulated_message(
            response, requested_model="model-a", identifiers=ResponseIdentifierSequence()
        )
    )


def decode_with_botocore(stream_bytes: bytes, split_size: int) -> list[EventStreamMessage]:
    buffer = EventStreamBuffer()
    messages: list[EventStreamMessage] = []

    for start in range(0, len(stream_bytes), split_size):
        buffer.add_data(stream_bytes[start : start + split_size])
        messages.extend(buffer)

    return messages


# ---- Binary framing ------------------------------------------------------------------------


def test_frame_layout_and_checksums() -> None:
    frame = encode_event_stream_frame([("ab", "xyz")], b"PAYLOAD")
    total_length, headers_length, prelude_checksum = struct.unpack("!III", frame[:12])

    assert total_length == len(frame) == 12 + 9 + 7 + 4
    assert headers_length == 9
    assert prelude_checksum == zlib.crc32(frame[:8])
    assert frame[12:21] == b"\x02ab\x07\x00\x03xyz"
    assert frame[21:28] == b"PAYLOAD"
    assert struct.unpack("!I", frame[-4:])[0] == zlib.crc32(frame[:-4])


@pytest.mark.parametrize("split_size", [1, 7, 4096])
def test_botocore_decodes_concatenated_frames_split_anywhere(split_size: int) -> None:
    frames = (
        encode_event_stream_frame([(":event-type", "chunk"), ("name", "välue")], b'{"a":1}'),
        encode_event_stream_frame([], b""),
        encode_event_stream_frame([("only", "header")], bytes(range(256))),
    )

    decoded = decode_with_botocore(b"".join(frames), split_size)

    assert [message.headers for message in decoded] == [
        {":event-type": "chunk", "name": "välue"},
        {},
        {"only": "header"},
    ]
    assert [message.payload for message in decoded] == [b'{"a":1}', b"", bytes(range(256))]


def test_overlong_header_names_and_values_are_refused() -> None:
    with pytest.raises(InvalidSimulationError, match="name too long"):
        encode_event_stream_frame([("n" * 256, "v")], b"")

    with pytest.raises(InvalidSimulationError, match="over 65535 bytes"):
        encode_event_stream_frame([("name", "v" * 65536)], b"")

    longest = encode_event_stream_frame([("n" * 255, "v" * 65535)], b"")
    assert decode_with_botocore(longest, 4096)[0].headers == {"n" * 255: "v" * 65535}


# ---- Messages ------------------------------------------------------------------------------


def test_message_frames_are_chunk_events_carrying_base64_json() -> None:
    message = complete_message()
    frames = encode_message_as_event_stream_frames(message)
    decoded = decode_with_botocore(b"".join(frames), 4096)

    assert len(decoded) == len(frames) == len(encode_message_as_event_frames(message))
    for item in decoded:
        assert item.headers == {
            ":event-type": "chunk",
            ":content-type": "application/json",
            ":message-type": "event",
        }
        chunk = json.loads(item.payload)
        assert set(chunk) == {"bytes"}
        assert json.loads(base64.b64decode(chunk["bytes"]))["type"]


def test_the_sdk_decoder_yields_the_same_events_as_the_sse_encoder() -> None:
    message = complete_message()
    decoder = AWSEventStreamDecoder()

    decoded = list(decoder.iter_bytes(iter(encode_message_as_event_stream_frames(message))))
    server_sent = [frame.decode("utf-8") for frame in encode_message_as_event_frames(message)]

    assert [f"event: {event.event}\ndata: {event.data}\n\n" for event in decoded] == server_sent
