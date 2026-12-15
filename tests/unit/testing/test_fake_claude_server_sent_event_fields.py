"""Unit tests for the generic block encoding of ``server_sent_events``.

Contract under test
-------------------
- The start block is the block minus its streamed fields: extra fields such as
  ``caller``, ``cache_control`` or unknown future fields arrive unchanged.
- A non-empty ``citations`` list arrives as one ``citations_delta`` per citation and
  is absent from the start block; an empty or null ``citations`` stays in the start.
- ``server_tool_use`` input streams through ``input_json_delta`` like ``tool_use``.
- Replaying the deltas onto the start blocks rebuilds every block exactly.

The SDK-level equality of ``stream`` and ``create`` is covered by the integration test
``test_fake_claude_stream_equals_create``.
"""

import json
from typing import Any

from base_harness.testing.server_sent_events import encode_message_as_event_frames
from base_harness.testing.simulated_content import SimulatedUsage


def message_with(blocks: list[dict[str, object]]) -> dict[str, object]:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "model-a",
        "content": blocks,
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": SimulatedUsage().as_wire_dict(),
    }


def citation(start: int) -> dict[str, object]:
    return {
        "type": "char_location",
        "cited_text": "Paris",
        "document_index": 0,
        "document_title": "Atlas",
        "start_char_index": start,
        "end_char_index": start + 5,
    }


def events_of(message: dict[str, object]) -> list[dict[str, Any]]:
    payloads = []
    for frame in encode_message_as_event_frames(message):
        data_line = frame.decode("utf-8").split("\n")[1]
        payloads.append(json.loads(data_line.removeprefix("data: ")))

    return payloads


def rebuilt_blocks(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Apply the deltas to the start blocks, the way the SDK accumulates them."""
    blocks: list[dict[str, Any]] = []
    tool_input_json: dict[int, str] = {}

    for event in events:
        if event["type"] == "content_block_start":
            blocks.append(dict(event["content_block"]))
            continue
        if event["type"] == "content_block_stop" and event["index"] in tool_input_json:
            blocks[event["index"]]["input"] = json.loads(tool_input_json[event["index"]])
            continue
        if event["type"] != "content_block_delta":
            continue

        index = event["index"]
        delta = event["delta"]
        block = blocks[index]

        if delta["type"] == "text_delta":
            block["text"] += delta["text"]
        elif delta["type"] == "citations_delta":
            block["citations"] = [*(block.get("citations") or []), delta["citation"]]
        elif delta["type"] == "input_json_delta":
            tool_input_json[index] = tool_input_json.get(index, "") + delta["partial_json"]

    return blocks


def test_extra_fields_reach_the_start_block_and_blocks_rebuild_exactly() -> None:
    blocks: list[dict[str, object]] = [
        {"type": "text", "text": "Paris it is.", "citations": [citation(0), citation(9)]},
        {"type": "text", "text": "Plain.", "citations": None, "future_field": 1},
        {
            "type": "tool_use",
            "id": "toolu_1",
            "name": "get_weather",
            "input": {"city": "Paris"},
            "caller": {"type": "direct"},
        },
        {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"q": "x"}},
    ]
    events = events_of(message_with(blocks))

    starts = [event["content_block"] for event in events if event["type"] == "content_block_start"]
    assert starts[0] == {"type": "text", "text": ""}
    assert starts[1] == {"type": "text", "text": "", "citations": None, "future_field": 1}
    assert starts[2] == {
        "type": "tool_use",
        "id": "toolu_1",
        "name": "get_weather",
        "input": {},
        "caller": {"type": "direct"},
    }
    assert starts[3] == {
        "type": "server_tool_use",
        "id": "srvtoolu_1",
        "name": "web_search",
        "input": {},
    }

    citation_deltas = [
        event["delta"]
        for event in events
        if event["type"] == "content_block_delta" and event["index"] == 0
    ]
    assert citation_deltas[:2] == [
        {"type": "citations_delta", "citation": citation(0)},
        {"type": "citations_delta", "citation": citation(9)},
    ]

    assert rebuilt_blocks(events) == blocks
