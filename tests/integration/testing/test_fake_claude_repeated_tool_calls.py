"""Integration: a model that repeats the same tool call never repeats a tool use id.

Contract under test
-------------------
A real agent loop (``AsyncAnthropic``, ``reply.to_param()`` appended to the history,
tool results answered in one user message) scripted with the very same
``tool_use_response`` dict twice:
- gets a fresh, server-assigned ``toolu_fake_<n>`` id on every turn, so the third
  request is not refused for a duplicate ``tool_use`` id;
- message ids are ``msg_fake_1``, ``msg_fake_2``, ... in order;
- the scripted dict itself is never mutated, and the journal has no failures.
"""

import copy
from collections.abc import Callable

from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.types import MessageParam, ToolParam, ToolUseBlock

from base_harness.testing import (
    FakeClaudeServer,
    ScriptedPolicy,
    SimulatedToolCall,
    Surface,
    text_response,
    tool_use_response,
)

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClientFactory = Callable[[FakeClaudeServer, Surface], ClaudeClient]

MODEL_IDENTIFIER = "claude-opus-5-5"


def weather_tools() -> list[ToolParam]:
    return [{"name": "get_weather", "input_schema": {"type": "object"}}]


async def test_repeated_tool_calls_get_fresh_ids(client_for: ClientFactory) -> None:
    repeated_call = tool_use_response(
        [SimulatedToolCall(name="get_weather", arguments={"city": "Paris"})]
    )
    pristine_call = copy.deepcopy(repeated_call)
    policy = ScriptedPolicy([repeated_call, repeated_call, text_response("Still 18C.")])

    async with FakeClaudeServer(policy) as server:
        client = client_for(server, "anthropic")
        history: list[MessageParam] = [{"role": "user", "content": "Keep checking Paris."}]
        tool_use_identifiers: list[str] = []
        message_identifiers: list[str] = []

        for _turn in range(3):
            reply = await client.messages.create(
                model=MODEL_IDENTIFIER, max_tokens=64, tools=weather_tools(), messages=history
            )
            message_identifiers.append(reply.id)
            tool_uses = [block for block in reply.content if isinstance(block, ToolUseBlock)]
            if not tool_uses:
                break

            history.append(reply.to_param())
            history.append(
                {
                    "role": "user",
                    "content": [
                        {"type": "tool_result", "tool_use_id": tool_use.id, "content": "18C"}
                        for tool_use in tool_uses
                    ],
                }
            )
            tool_use_identifiers.extend(tool_use.id for tool_use in tool_uses)

    assert tool_use_identifiers == ["toolu_fake_1", "toolu_fake_2"]
    assert message_identifiers == ["msg_fake_1", "msg_fake_2", "msg_fake_3"]
    assert repeated_call == pristine_call
    server.journal.assert_no_failures()
