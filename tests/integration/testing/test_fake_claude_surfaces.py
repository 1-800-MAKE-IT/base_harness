"""Integration: the real SDK client of each surface creates and streams against the fake.

Contract under test
-------------------
On each surface (``ANTHROPIC``, ``BEDROCK_MANTLE``, ``BEDROCK_RUNTIME``), with the real
SDK client built by the ``client_for`` fixture:
- ``messages.create`` returns the scripted reply (its content blocks, stop reason and
  usage), and the journal records the request with its surface, its model id (from the
  body, or from the path on bedrock-runtime) and ``streaming`` false;
- ``messages.stream(...).get_final_message()`` rebuilds exactly the same reply from
  the SSE or AWS eventstream events, and the journal records ``streaming`` true.
Every request passes the protocol validators (no journal failures).
"""

from collections.abc import Callable

import pytest
from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.types import MessageParam

from base_harness.testing import (
    ClaudeSurface,
    FakeClaudeServer,
    ScriptedPolicy,
    SimulatedResponse,
    tool_use_reply,
)

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClientFactory = Callable[[FakeClaudeServer, ClaudeSurface], ClaudeClient]

MODEL = "claude-opus-5-5"
QUESTION: list[MessageParam] = [{"role": "user", "content": "Weather in Paris?"}]


def scripted_reply() -> SimulatedResponse:
    return tool_use_reply("get_weather", {"city": "Paris"}, text="Checking.")


@pytest.mark.parametrize("surface", tuple(ClaudeSurface))
async def test_create_round_trips_the_reply(
    surface: ClaudeSurface, client_for: ClientFactory
) -> None:
    reply = scripted_reply()

    with FakeClaudeServer(ScriptedPolicy([reply])) as server:
        client = client_for(server, surface)
        message = await client.messages.create(model=MODEL, max_tokens=64, messages=QUESTION)

    assert [block.to_dict() for block in message.content] == [
        dict(block) for block in reply.content
    ]
    assert message.stop_reason == reply.stop_reason
    assert message.usage.to_dict() == dict(reply.usage)

    [request] = server.journal.requests
    assert (request.surface, request.model_identifier, request.streaming) == (surface, MODEL, False)
    server.journal.assert_no_failures()


@pytest.mark.parametrize("surface", tuple(ClaudeSurface))
async def test_the_streamed_final_message_equals_the_reply(
    surface: ClaudeSurface, client_for: ClientFactory
) -> None:
    reply = scripted_reply()

    with FakeClaudeServer(ScriptedPolicy([reply])) as server:
        client = client_for(server, surface)
        async with client.messages.stream(model=MODEL, max_tokens=64, messages=QUESTION) as stream:
            message = await stream.get_final_message()

    assert [block.to_dict() for block in message.content] == [
        dict(block) for block in reply.content
    ]
    assert message.stop_reason == reply.stop_reason
    assert message.usage.to_dict() == dict(reply.usage)

    [request] = server.journal.requests
    assert request.streaming
    server.journal.assert_no_failures()
