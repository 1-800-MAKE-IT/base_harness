"""Integration: streaming through the real ``AsyncAnthropic`` SSE parser and accumulator.

Contract under test
-------------------
The fake server's chunked SSE stream is consumed by the real SDK (on the ``anthropic``
surface; the per-surface stream round trips are in ``test_fake_claude_surfaces``), and:
- ``messages.stream`` + ``get_final_message()`` rebuild text and thinking blocks, with
  the thinking signature preserved, from split ``text_delta``/``thinking_delta`` events
  and a ``signature_delta``;
- several ``tool_use`` blocks in one response are rebuilt from two
  ``input_json_delta`` chunks each, with nested and non-ASCII arguments intact;
- refusals carry ``stop_details`` through ``message_delta``;
- ``messages.create(stream=True)`` yields the raw event sequence (``ping`` is consumed
  by the SDK) and the journal marks the request as streaming.
"""

from collections.abc import Callable

from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.types import TextBlock, ThinkingBlock, ToolUseBlock

from base_harness.testing import (
    FakeClaudeServer,
    ScriptedPolicy,
    SimulatedToolCall,
    SimulatedUsage,
    Surface,
    fake_signature,
    refusal_response,
    text_response,
    tool_use_response,
)

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClientFactory = Callable[[FakeClaudeServer, Surface], ClaudeClient]

MODEL_IDENTIFIER = "claude-opus-5-5"


async def test_stream_text_and_thinking_preserves_the_signature(
    client_for: ClientFactory,
) -> None:
    usage = SimulatedUsage(input_tokens=40, output_tokens=12, cache_read_input_tokens=30)
    policy = ScriptedPolicy(
        [text_response("Streamed answer.", thinking="Careful thought.", usage=usage)]
    )

    async with FakeClaudeServer(policy) as server:
        client = client_for(server, "anthropic")
        async with client.messages.stream(
            model=MODEL_IDENTIFIER, max_tokens=256, messages=[{"role": "user", "content": "Go"}]
        ) as stream:
            event_types = [event.type async for event in stream]
            final = await stream.get_final_message()

    assert event_types.count("thinking") == 2
    assert event_types.count("signature") == 1
    assert event_types.count("text") == 2

    thinking, text = final.content
    assert isinstance(thinking, ThinkingBlock)
    assert thinking.thinking == "Careful thought."
    assert thinking.signature == fake_signature("Careful thought.")
    assert isinstance(text, TextBlock)
    assert text.text == "Streamed answer."
    assert final.stop_reason == "end_turn"
    assert final.model == MODEL_IDENTIFIER
    assert (final.usage.input_tokens, final.usage.output_tokens) == (40, 12)
    assert final.usage.cache_read_input_tokens == 30
    assert server.journal.last().is_streaming


async def test_stream_multiple_tool_uses_accumulates_input_json(
    client_for: ClientFactory,
) -> None:
    search_arguments: dict[str, object] = {
        "query": {"terms": ["café", "line\nbreak"], "limit": 3},
        "exact": True,
    }
    calls = [
        SimulatedToolCall(name="search", arguments=search_arguments),
        SimulatedToolCall(name="get_time", arguments={}),
    ]
    response = tool_use_response(calls, text="Searching.", thinking="Two tools.")

    async with FakeClaudeServer(ScriptedPolicy([response])) as server:
        client = client_for(server, "anthropic")
        async with client.messages.stream(
            model=MODEL_IDENTIFIER, max_tokens=256, messages=[{"role": "user", "content": "Go"}]
        ) as stream:
            event_types = [event.type async for event in stream]
            final = await stream.get_final_message()

    tool_uses = [block for block in final.content if isinstance(block, ToolUseBlock)]
    assert [block.type for block in final.content] == ["thinking", "text", "tool_use", "tool_use"]
    assert [(block.id, block.name, block.input) for block in tool_uses] == [
        ("toolu_fake_1", "search", search_arguments),
        ("toolu_fake_2", "get_time", {}),
    ]
    assert event_types.count("input_json") == 4
    assert final.stop_reason == "tool_use"


async def test_stream_refusal_carries_stop_details(client_for: ClientFactory) -> None:
    policy = ScriptedPolicy([refusal_response(category="bio", explanation="Declined.")])

    async with FakeClaudeServer(policy) as server:
        client = client_for(server, "anthropic")
        async with client.messages.stream(
            model=MODEL_IDENTIFIER, max_tokens=256, messages=[{"role": "user", "content": "Go"}]
        ) as stream:
            final = await stream.get_final_message()

    assert final.stop_reason == "refusal"
    assert final.stop_details is not None
    assert (final.stop_details.category, final.stop_details.explanation) == ("bio", "Declined.")


async def test_raw_create_stream_yields_the_event_sequence(
    client_for: ClientFactory,
) -> None:
    async with FakeClaudeServer(ScriptedPolicy([text_response("Hi!")])) as server:
        client = client_for(server, "anthropic")
        raw_stream = await client.messages.create(
            model=MODEL_IDENTIFIER,
            max_tokens=256,
            messages=[{"role": "user", "content": "Go"}],
            stream=True,
        )
        event_types = [event.type async for event in raw_stream]

    assert event_types == [
        "message_start",
        "content_block_start",
        "content_block_delta",
        "content_block_delta",
        "content_block_stop",
        "message_delta",
        "message_stop",
    ]
    assert server.journal.last().body["stream"] is True
