"""Integration: scripted errors and protocol violations reach the real SDK as its exceptions.

Contract under test
-------------------
- Each ``SimulatedError`` builder makes the real SDK client raise the matching
  exception: ``rate_limited`` ``RateLimitError``, ``overloaded`` ``OverloadedError``,
  ``authentication_failed`` ``AuthenticationError``, ``invalid_request``
  ``BadRequestError`` and ``not_found`` ``NotFoundError``.
- A request that breaks a protocol rule (here a ``tool_use`` left unanswered) is refused
  with ``anthropic.BadRequestError`` before the policy is asked (its script is empty, so
  asking it would give a 500), and the violation is in the journal's failures.
The clients are built by the ``client_for`` fixture with ``max_retries=0``.
"""

from collections.abc import Callable

import anthropic
import pytest
from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.types import MessageParam

from base_harness.testing import (
    ClaudeSurface,
    FakeClaudeServer,
    ScriptedPolicy,
    SimulatedError,
    authentication_failed,
    invalid_request,
    not_found,
    overloaded,
    rate_limited,
)

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClientFactory = Callable[[FakeClaudeServer, ClaudeSurface], ClaudeClient]

MODEL = "claude-opus-5-5"
QUESTION: list[MessageParam] = [{"role": "user", "content": "Hello"}]


@pytest.mark.parametrize(
    ("error", "expected_exception"),
    [
        (rate_limited(), anthropic.RateLimitError),
        (overloaded(), anthropic.OverloadedError),
        (authentication_failed(), anthropic.AuthenticationError),
        (invalid_request("Simulated bad request."), anthropic.BadRequestError),
        (not_found(), anthropic.NotFoundError),
    ],
)
async def test_each_simulated_error_raises_the_matching_sdk_exception(
    error: SimulatedError,
    expected_exception: type[anthropic.APIStatusError],
    client_for: ClientFactory,
) -> None:
    with FakeClaudeServer(ScriptedPolicy([error])) as server:
        client = client_for(server, ClaudeSurface.ANTHROPIC)

        with pytest.raises(expected_exception):
            await client.messages.create(model=MODEL, max_tokens=64, messages=QUESTION)


async def test_a_protocol_violation_is_refused_and_journaled(client_for: ClientFactory) -> None:
    unanswered_call: list[MessageParam] = [
        {"role": "user", "content": "Weather in Paris?"},
        {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": "toolu_1", "name": "get_weather", "input": {}}],
        },
        {"role": "user", "content": "Go on."},
    ]

    with FakeClaudeServer(ScriptedPolicy([])) as server:
        client = client_for(server, ClaudeSurface.ANTHROPIC)

        with pytest.raises(anthropic.BadRequestError):
            await client.messages.create(
                model=MODEL,
                max_tokens=64,
                messages=unanswered_call,
                tools=[{"name": "get_weather", "input_schema": {"type": "object"}}],
            )

    [failure] = server.journal.failures
    assert "'toolu_1'" in failure
