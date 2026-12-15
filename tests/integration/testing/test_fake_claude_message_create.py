"""Integration: non-streaming ``messages.create`` end to end, through ``AsyncAnthropic``.

Contract under test
-------------------
The real Anthropic API client (fake API key, real HTTP) talks to the fake server; what
is checked here does not depend on the surface, so it runs on ``anthropic`` only:
- text, thinking and tool use responses parse into the SDK's typed blocks, with the
  thinking signature intact, server-assigned ids (``msg_fake_<n>``, ``toolu_fake_<n>``)
  and ``_request_id`` taken from the ``request-id`` header;
- the journal captures what crossed the wire: surface, path, model, the ``Bearer``
  scheme, header names and the body (system cache markers, tools, effort);
- a thinking block sent back via ``message.to_param()`` reaches the server unchanged,
  and tool results sent in one user message are visible to ``last_tool_results``;
- refusals (``stop_details``) and truncation (``max_tokens``) parse;
- ``count_tokens`` reaches the fake ``/v1/messages/count_tokens`` route.
"""

from collections.abc import Callable

from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.types import TextBlock, ThinkingBlock, ToolParam, ToolUseBlock

from base_harness.testing import (
    FakeClaudeServer,
    ScriptedPolicy,
    SimulatedToolCall,
    Surface,
    fake_signature,
    last_tool_results,
    refusal_response,
    text_response,
    tool_use_response,
    truncated_response,
)

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClientFactory = Callable[[FakeClaudeServer, Surface], ClaudeClient]

MODEL_IDENTIFIER = "claude-opus-5-5"


def weather_and_time_tools() -> list[ToolParam]:
    return [
        {"name": "get_weather", "input_schema": {"type": "object", "properties": {}}},
        {"name": "get_time", "input_schema": {"type": "object", "properties": {}}},
    ]


async def test_text_create_and_journal_capture(client_for: ClientFactory) -> None:
    async with FakeClaudeServer(ScriptedPolicy([text_response("Hello there.")])) as server:
        client = client_for(server, "anthropic")
        message = await client.messages.create(
            model=MODEL_IDENTIFIER,
            max_tokens=256,
            system=[
                {"type": "text", "text": "You are terse.", "cache_control": {"type": "ephemeral"}}
            ],
            tools=[{"name": "get_weather", "input_schema": {"type": "object", "properties": {}}}],
            output_config={"effort": "high"},
            messages=[{"role": "user", "content": "Hi"}],
        )

    assert isinstance(message.content[0], TextBlock)
    assert message.content[0].text == "Hello there."
    assert message.id == "msg_fake_1"
    assert message.model == MODEL_IDENTIFIER
    assert message.stop_reason == "end_turn"
    assert message.usage.input_tokens == 25
    assert message._request_id == "req_fake_1"

    recorded = server.journal.last()
    assert recorded.surface == "anthropic"
    assert recorded.path == "/v1/messages"
    assert recorded.model_identifier == MODEL_IDENTIFIER
    assert recorded.authorization_scheme == "Bearer"
    assert {"anthropic-version", "authorization"} <= recorded.header_names
    assert not recorded.is_streaming
    assert recorded.system_text() == "You are terse."
    assert recorded.tool_names() == ("get_weather",)
    assert recorded.body["output_config"] == {"effort": "high"}
    server.journal.assert_no_failures()


async def test_thinking_signature_survives_a_round_trip(
    client_for: ClientFactory,
) -> None:
    policy = ScriptedPolicy([text_response("42", thinking="Six times seven."), text_response("ok")])

    async with FakeClaudeServer(policy) as server:
        client = client_for(server, "anthropic")
        first = await client.messages.create(
            model=MODEL_IDENTIFIER,
            max_tokens=256,
            thinking={"type": "adaptive"},
            messages=[{"role": "user", "content": "Six times seven?"}],
        )
        await client.messages.create(
            model=MODEL_IDENTIFIER,
            max_tokens=256,
            thinking={"type": "adaptive"},
            messages=[
                {"role": "user", "content": "Six times seven?"},
                first.to_param(),
                {"role": "user", "content": "Thanks."},
            ],
        )

    thinking = first.content[0]
    assert isinstance(thinking, ThinkingBlock)
    assert thinking.signature == fake_signature("Six times seven.")

    returned_assistant_message = server.journal.last().messages()[1]
    assert returned_assistant_message["role"] == "assistant"
    assert returned_assistant_message["content"] == (
        {
            "signature": fake_signature("Six times seven."),
            "thinking": "Six times seven.",
            "type": "thinking",
        },
        {"text": "42", "type": "text"},
    )


async def test_tool_use_create_and_grouped_tool_results(
    client_for: ClientFactory,
) -> None:
    calls = [
        SimulatedToolCall(name="get_weather", arguments={"city": "Paris"}),
        SimulatedToolCall(name="get_time", arguments={"zone": "Europe/Paris"}),
    ]
    policy = ScriptedPolicy([tool_use_response(calls), text_response("Done.")])

    async with FakeClaudeServer(policy) as server:
        client = client_for(server, "anthropic")
        first = await client.messages.create(
            model=MODEL_IDENTIFIER,
            max_tokens=256,
            tools=weather_and_time_tools(),
            messages=[{"role": "user", "content": "Go"}],
        )
        tool_uses = [block for block in first.content if isinstance(block, ToolUseBlock)]
        await client.messages.create(
            model=MODEL_IDENTIFIER,
            max_tokens=256,
            tools=weather_and_time_tools(),
            messages=[
                {"role": "user", "content": "Go"},
                first.to_param(),
                {
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": tool_use.id, "content": "ok"}
                        for tool_use in tool_uses
                    ],
                },
            ],
        )

    assert first.stop_reason == "tool_use"
    assert [(block.id, block.name, block.input) for block in tool_uses] == [
        ("toolu_fake_1", "get_weather", {"city": "Paris"}),
        ("toolu_fake_2", "get_time", {"zone": "Europe/Paris"}),
    ]
    results = last_tool_results(server.journal.last())
    assert [result["tool_use_id"] for result in results] == ["toolu_fake_1", "toolu_fake_2"]


async def test_refusal_and_truncation(client_for: ClientFactory) -> None:
    policy = ScriptedPolicy([refusal_response(), truncated_response(partial_text="The answ")])

    async with FakeClaudeServer(policy) as server:
        client = client_for(server, "anthropic")
        refused = await client.messages.create(
            model=MODEL_IDENTIFIER, max_tokens=256, messages=[{"role": "user", "content": "x"}]
        )
        truncated = await client.messages.create(
            model=MODEL_IDENTIFIER, max_tokens=4, messages=[{"role": "user", "content": "x"}]
        )

    assert refused.stop_reason == "refusal"
    assert refused.content == []
    assert refused.stop_details is not None
    assert refused.stop_details.category == "cyber"
    assert truncated.stop_reason == "max_tokens"


async def test_count_tokens_reaches_the_fake_route(client_for: ClientFactory) -> None:
    async with FakeClaudeServer(ScriptedPolicy([])) as server:
        client = client_for(server, "anthropic")
        counted = await client.messages.count_tokens(
            model=MODEL_IDENTIFIER, messages=[{"role": "user", "content": "Count me."}]
        )

    assert counted.input_tokens > 0
    assert server.journal.last().path == "/v1/messages/count_tokens"
    server.journal.assert_no_failures()
