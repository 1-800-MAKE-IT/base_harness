"""Integration: the real SDK client of each surface creates and streams against the fake.

Contract under test
-------------------
On each surface (``ANTHROPIC``, ``BEDROCK_MANTLE``, ``BEDROCK_RUNTIME``), with the real
SDK client built by the ``client_for`` fixture, ``messages.create`` and
``messages.stream(...).get_final_message()`` both return exactly the scripted reply: its
content blocks (characters outside ASCII included), stop reason and usage. The journal
records the request with its surface, its model id (from the body, or decoded from the path
on bedrock-runtime) and whether it streamed, and no protocol violation.
"""

from collections.abc import Callable

import pytest
from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.types import Message, MessageParam

from base_harness.testing import (
    ClaudeSurface,
    FakeClaudeServer,
    ScriptedPolicy,
    tool_use_reply,
)

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClientFactory = Callable[[FakeClaudeServer, ClaudeSurface], ClaudeClient]

# An id with a slash: the SDK escapes it in the bedrock-runtime path.
MODEL = "inference-profile/claude-opus-5-5"
QUESTION: list[MessageParam] = [{"role": "user", "content": "Weather in Zürich?"}]


@pytest.mark.parametrize("streaming", [False, True], ids=["create", "stream"])
@pytest.mark.parametrize("surface", tuple(ClaudeSurface))
async def test_the_sdk_rebuilds_the_scripted_reply(
    surface: ClaudeSurface, streaming: bool, client_for: ClientFactory
) -> None:
    reply = tool_use_reply("get_weather", {"city": "Zürich"}, text="Checking… 🌦")

    message: Message

    with FakeClaudeServer(ScriptedPolicy([reply])) as server:
        messages = client_for(server, surface).messages

        if streaming:
            async with messages.stream(model=MODEL, max_tokens=64, messages=QUESTION) as stream:
                message = await stream.get_final_message()
        else:
            message = await messages.create(model=MODEL, max_tokens=64, messages=QUESTION)

    server.journal.assert_no_failures()
    assert [block.to_dict() for block in message.content] == list(reply.content)
    assert message.stop_reason == reply.stop_reason
    assert message.usage.to_dict() == reply.usage

    [request] = server.journal.requests
    assert (request.surface, request.model_identifier) == (surface, MODEL)
    assert request.streaming is streaming
