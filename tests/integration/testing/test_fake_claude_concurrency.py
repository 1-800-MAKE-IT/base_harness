"""Integration: concurrent real-SDK requests against one fake server.

Contract under test
-------------------
- Many simultaneous requests (plain and streaming, through one client's connection
  pool, so over several keep-alive connections served by parallel handler threads) are
  each answered with the response meant for them.
- Every request is journaled exactly once, request ids are unique, and no server-side
  failure is recorded.
- ``RuleBasedPolicy`` and ``RoutedPolicy`` stay correct under concurrency: answers are
  derived from each request (its last user text and its system prompt marker).
"""

import asyncio
from collections.abc import Callable

from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.types import Message, MessageParam, TextBlock

from base_harness.testing import (
    FakeClaudeServer,
    RecordedRequest,
    RoutedPolicy,
    RuleBasedPolicy,
    Surface,
    last_user_text,
    text_response,
)

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClientFactory = Callable[[FakeClaudeServer, Surface], ClaudeClient]

MODEL_IDENTIFIER = "claude-opus-5-5"
REQUEST_COUNT = 16


def echo(prefix: str) -> Callable[[RecordedRequest], dict[str, object]]:
    def answer(request: RecordedRequest) -> dict[str, object]:
        return text_response(f"{prefix}: {last_user_text(request)}")

    return answer


def first_text(message: Message) -> str:
    block = message.content[0]
    assert isinstance(block, TextBlock)

    return block.text


async def test_concurrent_plain_and_streaming_requests(
    client_for: ClientFactory,
) -> None:
    policy = RoutedPolicy(
        {"[reviewer]": echo("reviewer")},
        default=RuleBasedPolicy(
            [(lambda request: "urgent" in last_user_text(request), echo("urgent"))],
            fallback=echo("worker"),
        ),
    )

    async with FakeClaudeServer(policy) as server:
        client = client_for(server, "anthropic")

        async def ask(position: int) -> tuple[int, str, str | None]:
            system = "You are the [reviewer]." if position % 4 == 0 else "You are a worker."
            task = f"task {position} urgent" if position % 4 == 1 else f"task {position}"
            messages: list[MessageParam] = [{"role": "user", "content": task}]

            if position % 2 == 0:
                message = await client.messages.create(
                    model=MODEL_IDENTIFIER, max_tokens=64, system=system, messages=messages
                )
                return position, first_text(message), message._request_id

            async with client.messages.stream(
                model=MODEL_IDENTIFIER, max_tokens=64, system=system, messages=messages
            ) as stream:
                final = await stream.get_final_message()

            return position, first_text(final), None

        results = await asyncio.gather(*(ask(position) for position in range(REQUEST_COUNT)))

    for position, text, _request_identifier in results:
        if position % 4 == 0:
            assert text == f"reviewer: task {position}"
        elif position % 4 == 1:
            assert text == f"urgent: task {position} urgent"
        else:
            assert text == f"worker: task {position}"

    request_identifiers = [identifier for _, _, identifier in results if identifier is not None]
    assert len(set(request_identifiers)) == REQUEST_COUNT // 2
    assert server.journal.count == REQUEST_COUNT
    server.journal.assert_no_failures()
