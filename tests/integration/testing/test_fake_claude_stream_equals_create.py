"""Integration: a streamed message equals the same message fetched with ``create``.

Contract under test
-------------------
For every response builder, and for a hand-written message with citations
(``char_location``), a ``tool_use`` ``caller``, a ``server_tool_use`` block and a
``redacted_thinking`` block, the real ``AsyncAnthropic`` client's
``stream(...).get_final_message()`` equals ``create(...)`` field for field
(``model_dump()``, ignoring the stream-only ``parsed_output``). The same scripted dict,
with explicit ids, answers both calls.
"""

from collections.abc import Callable
from typing import Any

import pytest
from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.types import Message

from base_harness.testing import (
    FakeClaudeServer,
    ScriptedPolicy,
    SimulatedToolCall,
    SimulatedUsage,
    Surface,
    refusal_response,
    text_response,
    tool_use_response,
    truncated_response,
)

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClientFactory = Callable[[FakeClaudeServer, Surface], ClaudeClient]

MODEL_IDENTIFIER = "claude-opus-5-5"


def rich_message() -> dict[str, object]:
    citation = {
        "type": "char_location",
        "cited_text": "Paris is sunny.",
        "document_index": 0,
        "document_title": "Forecast",
        "start_char_index": 0,
        "end_char_index": 15,
    }
    weather_call = {
        "type": "tool_use",
        "id": "toolu_explicit",
        "name": "get_weather",
        "input": {"city": "Paris", "days": [1, 2]},
        "caller": {"type": "direct"},
    }
    search = {"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {}}

    return {
        "type": "message",
        "role": "assistant",
        "content": [
            {"type": "redacted_thinking", "data": "opaque-bytes"},
            {"type": "text", "text": "Paris is sunny.", "citations": [citation, citation]},
            search,
            weather_call,
        ],
        "stop_reason": "tool_use",
        "stop_sequence": None,
        "usage": SimulatedUsage(input_tokens=50, output_tokens=20).as_wire_dict(),
    }


def explicit_call(name: str, identifier: str) -> SimulatedToolCall:
    return SimulatedToolCall(name=name, arguments={"query": "café", "n": 3}, identifier=identifier)


RESPONSES = (
    pytest.param(lambda: text_response("Hello there.", thinking="Brief thought."), id="text"),
    pytest.param(
        lambda: tool_use_response(
            [explicit_call("search", "toolu_a"), explicit_call("get_time", "toolu_b")],
            text="Looking.",
            thinking="Two tools.",
        ),
        id="tool-use",
    ),
    pytest.param(lambda: refusal_response(category="bio", explanation="No."), id="refusal"),
    pytest.param(lambda: truncated_response(partial_text="The answer i"), id="truncated"),
    pytest.param(rich_message, id="citations-caller-server-tool-redacted"),
)


def comparable(message: Message) -> dict[str, Any]:
    dumped = message.model_dump()
    for block in dumped["content"]:
        block.pop("parsed_output", None)

    return dumped


@pytest.mark.parametrize("build_response", RESPONSES)
async def test_stream_equals_create(
    client_for: ClientFactory, build_response: Callable[[], dict[str, object]]
) -> None:
    scripted = {**build_response(), "id": "msg_same_for_both"}

    async with FakeClaudeServer(ScriptedPolicy([scripted, scripted])) as server:
        client = client_for(server, "anthropic")
        created = await client.messages.create(
            model=MODEL_IDENTIFIER, max_tokens=256, messages=[{"role": "user", "content": "Go"}]
        )
        async with client.messages.stream(
            model=MODEL_IDENTIFIER, max_tokens=256, messages=[{"role": "user", "content": "Go"}]
        ) as stream:
            streamed = await stream.get_final_message()

    assert comparable(streamed) == comparable(created)
    server.journal.assert_no_failures()
