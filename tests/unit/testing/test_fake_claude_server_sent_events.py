"""Unit tests for ``base_harness.testing.server_sent_events``.

Contract under test
-------------------
- Each frame is ``event: <name>`` + ``data: <json>`` + a blank line.
- Event order: ``message_start``, ``ping``, per block start/deltas/stop,
  ``message_delta``, ``message_stop``.
- ``message_start`` carries empty content, null stop fields, no ``stop_details`` and
  ``output_tokens`` 1.
- Text and thinking arrive in two deltas (one for a single character, none for empty
  text); thinking ends with a ``signature_delta``; tool input JSON arrives in two
  ``input_json_delta`` chunks that concatenate to the compact JSON of the input.
- ``message_delta`` carries the stop reason, ``stop_details`` when present and the
  output token count. Unknown block types are sent whole.
- Encoding is deterministic; malformed messages raise ``InvalidSimulationError``.

Messages are completed first (ids), as the server does. Generic block fields are tested
in ``test_fake_claude_server_sent_event_fields``; the SDK round trip in integration.
"""

import json

import pytest

from base_harness.testing.server_sent_events import (
    encode_message_as_event_frames,
    encode_message_as_events,
)
from base_harness.testing.simulated_content import SimulatedToolCall
from base_harness.testing.simulated_message_completion import (
    ResponseIdentifierSequence,
    complete_simulated_message,
)
from base_harness.testing.simulated_responses import (
    refusal_response,
    text_response,
    tool_use_response,
)
from base_harness.testing.testing_errors import InvalidSimulationError

type ParsedEvent = tuple[str, dict[str, object]]


def complete(message: dict[str, object]) -> dict[str, object]:
    return complete_simulated_message(
        message, requested_model="model-a", identifiers=ResponseIdentifierSequence()
    )


def parse_frames(message: dict[str, object]) -> list[ParsedEvent]:
    parsed: list[ParsedEvent] = []

    for frame in encode_message_as_event_frames(complete(message)):
        text = frame.decode("utf-8")
        assert text.endswith("\n\n")

        event_line, data_line = text.removesuffix("\n\n").split("\n")
        assert event_line.startswith("event: ")
        assert data_line.startswith("data: ")

        payload = json.loads(data_line.removeprefix("data: "))
        assert payload["type"] == event_line.removeprefix("event: ")
        parsed.append((event_line.removeprefix("event: "), payload))

    return parsed


def deltas_of(events: list[ParsedEvent], index: int) -> list[dict[str, object]]:
    deltas: list[dict[str, object]] = []
    for name, payload in events:
        if name == "content_block_delta" and payload["index"] == index:
            delta = payload["delta"]
            assert isinstance(delta, dict)
            deltas.append(delta)

    return deltas


def test_event_order_and_message_start() -> None:
    message = text_response("Hello", thinking="Hmm", model="model-b")
    events = parse_frames(message)

    assert [name for name, _payload in events] == [
        "message_start",
        "ping",
        "content_block_start",
        "content_block_delta",
        "content_block_delta",
        "content_block_delta",
        "content_block_stop",
        "content_block_start",
        "content_block_delta",
        "content_block_delta",
        "content_block_stop",
        "message_delta",
        "message_stop",
    ]

    start_message = events[0][1]["message"]
    assert isinstance(start_message, dict)
    assert start_message["content"] == []
    assert start_message["stop_reason"] is None
    assert start_message["model"] == "model-b"
    assert start_message["id"] == "msg_fake_1"
    assert start_message["usage"]["output_tokens"] == 1
    assert start_message["usage"]["input_tokens"] == 25


def test_thinking_and_text_deltas() -> None:
    message = text_response("Hello", thinking="Hmm")
    content = message["content"]
    assert isinstance(content, list)
    signature = content[0]["signature"]
    events = parse_frames(message)

    assert events[2][1]["content_block"] == {"type": "thinking", "thinking": "", "signature": ""}
    assert deltas_of(events, 0) == [
        {"type": "thinking_delta", "thinking": "H"},
        {"type": "thinking_delta", "thinking": "mm"},
        {"type": "signature_delta", "signature": signature},
    ]
    assert deltas_of(events, 1) == [
        {"type": "text_delta", "text": "He"},
        {"type": "text_delta", "text": "llo"},
    ]


@pytest.mark.parametrize(("text", "delta_count"), [("", 0), ("A", 1), ("AB", 2)])
def test_short_texts_use_fewer_deltas(text: str, delta_count: int) -> None:
    events = parse_frames(text_response(text))

    assert len(deltas_of(events, 0)) == delta_count
    assert "".join(str(delta["text"]) for delta in deltas_of(events, 0)) == text


def test_tool_input_arrives_in_two_json_chunks() -> None:
    arguments: dict[str, object] = {"query": {"terms": ["a", "b"], "limit": 3}, "note": "hé"}
    message = tool_use_response([SimulatedToolCall(name="search", arguments=arguments)])
    events = parse_frames(message)

    start_block = events[2][1]["content_block"]
    assert isinstance(start_block, dict)
    assert start_block["input"] == {}
    assert start_block["name"] == "search"

    chunks = [str(delta["partial_json"]) for delta in deltas_of(events, 0)]
    assert len(chunks) == 2
    assert json.loads("".join(chunks)) == arguments


def test_message_delta_carries_stop_reason_details_and_output_tokens() -> None:
    events = parse_frames(refusal_response(category="cyber", explanation="No."))
    message_delta = events[-2][1]

    start_message = events[0][1]["message"]
    assert isinstance(start_message, dict)
    assert "stop_details" not in start_message

    assert message_delta["delta"] == {
        "stop_reason": "refusal",
        "stop_sequence": None,
        "stop_details": {"type": "refusal", "category": "cyber", "explanation": "No."},
    }
    assert message_delta["usage"] == {"output_tokens": 10}


def test_unknown_block_types_are_sent_whole() -> None:
    message = text_response("x")
    message["content"] = [{"type": "redacted_thinking", "data": "opaque"}]
    events = parse_frames(message)

    assert events[2][1]["content_block"] == {"type": "redacted_thinking", "data": "opaque"}
    assert deltas_of(events, 0) == []


def test_encoding_is_deterministic_and_frames_join_to_the_stream() -> None:
    message = complete(text_response("Hello", thinking="Hmm"))

    assert encode_message_as_events(message) == encode_message_as_events(message)
    assert encode_message_as_events(message) == b"".join(encode_message_as_event_frames(message))


@pytest.mark.parametrize(
    "broken_field",
    [
        {"content": "not-a-list"},
        {"content": ["not-a-block"]},
        {"content": [{"type": "tool_use", "id": "toolu_1", "name": "x", "input": "no"}]},
        {"content": [{"type": "text"}]},
        {"usage": None},
        {"id": None},
    ],
)
def test_malformed_messages_are_rejected(broken_field: dict[str, object]) -> None:
    message = {**complete(text_response("x")), **broken_field}

    with pytest.raises(InvalidSimulationError):
        encode_message_as_event_frames(message)
