"""Integration: one ``create`` and one ``stream`` round trip per surface, with the real SDK.

Contract under test
-------------------
For each surface's real client (``AsyncAnthropic``, ``AsyncAnthropicBedrockMantle``,
``AsyncAnthropicBedrock``), each with its own wire model id:
- ``messages.create`` reaches the surface's path, the journal records the surface and
  the wire model id (from the body, or from the URL-decoded path on bedrock-runtime),
  and the reply is the scripted message with that model id;
- ``messages.stream(...).get_final_message()`` equals the ``create`` reply field for
  field, for a message with thinking, text and two tool uses: SSE on ``anthropic`` and
  ``bedrock_mantle``, the AWS binary eventstream (``invoke-with-response-stream``)
  decoded by botocore on ``bedrock_runtime``.
"""

from collections.abc import Callable
from typing import Any

import pytest
from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.types import Message, MessageParam, ToolParam

from base_harness.testing import (
    FakeClaudeServer,
    ScriptedPolicy,
    SimulatedToolCall,
    Surface,
    tool_use_response,
)

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClientFactory = Callable[[FakeClaudeServer, Surface], ClaudeClient]

SURFACE_CASES = (
    pytest.param("anthropic", "claude-opus-5-5", "/v1/messages", "/v1/messages", id="anthropic"),
    pytest.param(
        "bedrock_mantle",
        "anthropic.claude-opus-5-5",
        "/anthropic/v1/messages",
        "/anthropic/v1/messages",
        id="bedrock_mantle",
    ),
    pytest.param(
        "bedrock_runtime",
        "us.anthropic.claude-opus-5-5-v1:0",
        "/model/us.anthropic.claude-opus-5-5-v1:0/invoke",
        "/model/us.anthropic.claude-opus-5-5-v1:0/invoke-with-response-stream",
        id="bedrock_runtime",
    ),
)


def scripted_message() -> dict[str, object]:
    calls = [
        SimulatedToolCall(name="get_weather", arguments={"city": "Zürich"}, identifier="toolu_a"),
        SimulatedToolCall(name="get_time", arguments={"zone": "CET"}, identifier="toolu_b"),
    ]
    response = tool_use_response(calls, text="Checking both.", thinking="Two tools are needed.")

    return {**response, "id": "msg_same_for_both"}


def weather_and_time_tools() -> list[ToolParam]:
    return [
        {"name": "get_weather", "input_schema": {"type": "object", "properties": {}}},
        {"name": "get_time", "input_schema": {"type": "object", "properties": {}}},
    ]


def question() -> list[MessageParam]:
    return [{"role": "user", "content": "Weather and time in Zürich?"}]


def comparable(message: Message) -> dict[str, Any]:
    dumped = message.model_dump()
    for block in dumped["content"]:
        block.pop("parsed_output", None)

    return dumped


@pytest.mark.parametrize(
    ("surface", "model_identifier", "create_path", "stream_path"), SURFACE_CASES
)
async def test_create_then_stream_round_trip(
    client_for: ClientFactory,
    surface: Surface,
    model_identifier: str,
    create_path: str,
    stream_path: str,
) -> None:
    policy = ScriptedPolicy([scripted_message(), scripted_message()])

    async with FakeClaudeServer(policy) as server:
        client = client_for(server, surface)
        created = await client.messages.create(
            model=model_identifier,
            max_tokens=256,
            tools=weather_and_time_tools(),
            messages=question(),
        )
        create_record = server.journal.last()

        async with client.messages.stream(
            model=model_identifier,
            max_tokens=256,
            tools=weather_and_time_tools(),
            messages=question(),
        ) as stream:
            streamed = await stream.get_final_message()
        stream_record = server.journal.last()

    assert created.model == model_identifier
    assert [block.type for block in created.content] == ["thinking", "text", "tool_use", "tool_use"]
    assert comparable(streamed) == comparable(created)

    assert (create_record.surface, create_record.path) == (surface, create_path)
    assert (stream_record.surface, stream_record.path) == (surface, stream_path)
    assert create_record.model_identifier == model_identifier
    assert stream_record.model_identifier == model_identifier
    assert not create_record.is_streaming
    assert stream_record.is_streaming
    server.journal.assert_no_failures()
