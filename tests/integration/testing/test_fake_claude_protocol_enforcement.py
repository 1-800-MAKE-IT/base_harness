"""Integration: the real SDK sending protocol-breaking bodies gets ``BadRequestError``.

Contract under test
-------------------
The agent bugs the fake server exists to catch surface through the real clients:
- an aborted turn (an unanswered ``tool_use`` followed by a new user message) sent with
  ``messages.create`` raises ``anthropic.BadRequestError`` naming the ``tool_use`` id;
  the journal records the request and flags a ``"protocol_violation"``, the policy is
  not consulted, and ``assert_no_failures()`` fails the test;
- an agent loop that calls the model again right after appending the model's own reply
  (assistant prefill) is refused, as the real API refuses it;
- removed sampling parameters (``temperature`` via ``extra_body``) are refused when
  entering a stream;
- bedrock-runtime bodies (``anthropic_version``, no ``model``) are validated by the
  same rules;
- ``validate_protocol=False`` lets the same bad body through.
"""

from collections.abc import Callable

import anthropic
import pytest
from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.types import MessageParam, ToolParam

from base_harness.testing import (
    FakeClaudeError,
    FakeClaudeServer,
    ScriptedPolicy,
    Surface,
    text_response,
)

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClientFactory = Callable[[FakeClaudeServer, Surface], ClaudeClient]

MODEL_IDENTIFIER = "claude-opus-5-5"


def weather_tools() -> list[ToolParam]:
    return [{"name": "get_weather", "input_schema": {"type": "object"}}]


def aborted_turn() -> list[MessageParam]:
    """An unanswered tool_use followed by a new user message."""
    return [
        {"role": "user", "content": "Weather in Paris?"},
        {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": "toolu_fake_1", "name": "get_weather", "input": {}}
            ],
        },
        {"role": "user", "content": "Actually, never mind."},
    ]


async def test_aborted_turn_is_refused_and_flagged(client_for: ClientFactory) -> None:
    policy = ScriptedPolicy([text_response("unused")])

    async with FakeClaudeServer(policy) as server:
        client = client_for(server, "anthropic")

        with pytest.raises(anthropic.BadRequestError) as raised:
            await client.messages.create(
                model=MODEL_IDENTIFIER,
                max_tokens=64,
                tools=weather_tools(),
                messages=aborted_turn(),
            )

    assert raised.value.type == "invalid_request_error"
    assert "tool_use 'toolu_fake_1' has no matching tool_result" in str(raised.value.api_message)
    assert server.journal.count == 1
    assert [failure.kind for failure in server.journal.failures()] == ["protocol_violation"]
    assert policy.remaining_count == 1

    with pytest.raises(FakeClaudeError, match="protocol_violation"):
        server.journal.assert_no_failures()


async def test_calling_again_after_the_models_own_reply_is_refused(
    client_for: ClientFactory,
) -> None:
    policy = ScriptedPolicy([text_response("Paris is sunny."), text_response("unused")])

    async with FakeClaudeServer(policy) as server:
        client = client_for(server, "anthropic")
        history: list[MessageParam] = [{"role": "user", "content": "Weather in Paris?"}]
        reply = await client.messages.create(
            model=MODEL_IDENTIFIER, max_tokens=64, messages=history
        )
        history.append(reply.to_param())

        with pytest.raises(anthropic.BadRequestError, match="assistant prefill is not supported"):
            await client.messages.create(model=MODEL_IDENTIFIER, max_tokens=64, messages=history)

    assert policy.remaining_count == 1


async def test_sampling_parameters_are_refused_when_streaming(
    client_for: ClientFactory,
) -> None:
    async with FakeClaudeServer(ScriptedPolicy([text_response("unused")])) as server:
        client = client_for(server, "anthropic")

        with pytest.raises(anthropic.BadRequestError, match="temperature"):
            async with client.messages.stream(
                model=MODEL_IDENTIFIER,
                max_tokens=64,
                messages=[{"role": "user", "content": "Hi"}],
                extra_body={"temperature": 0.2},
            ) as stream:
                await stream.get_final_message()

    assert server.journal.last().is_streaming
    assert server.journal.failures()[0].kind == "protocol_violation"


async def test_bedrock_runtime_bodies_are_validated_too(client_for: ClientFactory) -> None:
    async with FakeClaudeServer(ScriptedPolicy([text_response("unused")])) as server:
        client = client_for(server, "bedrock_runtime")

        with pytest.raises(anthropic.BadRequestError, match="toolu_fake_1"):
            await client.messages.create(
                model=MODEL_IDENTIFIER,
                max_tokens=64,
                tools=weather_tools(),
                messages=aborted_turn(),
            )

    assert server.journal.last().surface == "bedrock_runtime"
    assert server.journal.failures()[0].kind == "protocol_violation"


async def test_validation_can_be_turned_off(client_for: ClientFactory) -> None:
    policy = ScriptedPolicy([text_response("Served anyway.")])

    async with FakeClaudeServer(policy, validate_protocol=False) as server:
        client = client_for(server, "anthropic")
        message = await client.messages.create(
            model=MODEL_IDENTIFIER, max_tokens=64, tools=weather_tools(), messages=aborted_turn()
        )

    assert message.stop_reason == "end_turn"
    server.journal.assert_no_failures()
