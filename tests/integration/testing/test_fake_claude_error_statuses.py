"""Integration: simulated errors map to the real SDK's typed exceptions and retry logic.

Contract under test
-------------------
- Every documented error status returned by a policy surfaces as the matching
  ``anthropic`` exception class, with ``status_code``, ``request_id`` (from the
  ``request-id`` header), and the error ``type``/message parsed from the body.
- On every surface, an error reaches the SDK the same way, for ``create`` and when
  entering a stream (bedrock-runtime streams go to ``invoke-with-response-stream``).
- ``retry_after_seconds`` reaches the SDK: with ``max_retries=1`` a throttled request is
  retried after the hinted delay and then succeeds.
- Script exhaustion and policy crashes surface as ``InternalServerError`` whose message
  explains the failure, are flagged in the journal, and are not retried even when the
  client allows retries (``x-should-retry: false``).
"""

from collections.abc import Callable

import anthropic
import pytest
from anthropic import AsyncAnthropic, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle

from base_harness.testing import (
    FakeClaudeServer,
    RecordedRequest,
    ScriptedPolicy,
    Surface,
    standard_http_error,
    text_response,
)

type ClaudeClient = AsyncAnthropic | AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClientFactory = Callable[[FakeClaudeServer, Surface], ClaudeClient]

MODEL_IDENTIFIER = "claude-opus-5-5"


@pytest.mark.parametrize(
    ("status", "expected_exception"),
    [
        (400, anthropic.BadRequestError),
        (401, anthropic.AuthenticationError),
        (403, anthropic.PermissionDeniedError),
        (404, anthropic.NotFoundError),
        (409, anthropic.ConflictError),
        (413, anthropic.ContentTooLargeError),
        (422, anthropic.UnprocessableEntityError),
        (429, anthropic.RateLimitError),
        (500, anthropic.InternalServerError),
        (503, anthropic.ServiceUnavailableError),
        (504, anthropic.GatewayTimeoutError),
        (529, anthropic.OverloadedError),
    ],
)
async def test_error_statuses_map_to_sdk_exceptions(
    client_for: ClientFactory,
    status: int,
    expected_exception: type[anthropic.APIStatusError],
) -> None:
    error = standard_http_error(status, message=f"Simulated {status}.")

    async with FakeClaudeServer(ScriptedPolicy([error])) as server:
        client = client_for(server, "anthropic")

        with pytest.raises(expected_exception) as raised:
            await client.messages.create(
                model=MODEL_IDENTIFIER, max_tokens=64, messages=[{"role": "user", "content": "x"}]
            )

    assert type(raised.value) is expected_exception
    assert raised.value.status_code == status
    assert raised.value.request_id == "req_fake_1"
    assert raised.value.type == error.error_type
    assert raised.value.api_message == f"Simulated {status}."


@pytest.mark.parametrize("surface", ["anthropic", "bedrock_mantle", "bedrock_runtime"])
async def test_errors_on_create_and_stream_reach_every_surface(
    client_for: ClientFactory, surface: Surface
) -> None:
    policy = ScriptedPolicy([standard_http_error(429), standard_http_error(529)])

    async with FakeClaudeServer(policy) as server:
        client = client_for(server, surface)

        with pytest.raises(anthropic.RateLimitError) as raised:
            await client.messages.create(
                model=MODEL_IDENTIFIER, max_tokens=64, messages=[{"role": "user", "content": "x"}]
            )

        with pytest.raises(anthropic.OverloadedError):
            async with client.messages.stream(
                model=MODEL_IDENTIFIER, max_tokens=64, messages=[{"role": "user", "content": "x"}]
            ) as stream:
                await stream.get_final_message()

    assert raised.value.request_id == "req_fake_1"
    assert server.journal.last().surface == surface
    assert server.journal.last().is_streaming


async def test_retry_after_hint_is_honoured(client_for: ClientFactory) -> None:
    throttled = standard_http_error(429, retry_after_seconds=0.01)
    policy = ScriptedPolicy([throttled, text_response("After retry.")])

    async with FakeClaudeServer(policy) as server:
        client = client_for(server, "anthropic").with_options(max_retries=1)
        message = await client.messages.create(
            model=MODEL_IDENTIFIER, max_tokens=64, messages=[{"role": "user", "content": "x"}]
        )

    assert message._request_id == "req_fake_2"
    assert server.journal.count == 2


async def test_script_exhaustion_is_reported_and_not_retried(
    client_for: ClientFactory,
) -> None:
    async with FakeClaudeServer(ScriptedPolicy([text_response("Only one.")])) as server:
        client = client_for(server, "anthropic").with_options(max_retries=2)
        await client.messages.create(
            model=MODEL_IDENTIFIER, max_tokens=64, messages=[{"role": "user", "content": "x"}]
        )

        with pytest.raises(anthropic.InternalServerError) as raised:
            await client.messages.create(
                model=MODEL_IDENTIFIER, max_tokens=64, messages=[{"role": "user", "content": "x"}]
            )

    assert raised.value.status_code == 500
    assert "ScriptedPolicy received request number 2" in str(raised.value.api_message)
    assert server.journal.script_exhausted()
    assert server.journal.count == 2


async def test_policy_crash_is_a_500_with_a_traceback_summary(
    client_for: ClientFactory,
) -> None:
    def crashing_policy(request: RecordedRequest) -> dict[str, object]:
        raise KeyError("missing fixture")

    async with FakeClaudeServer(ScriptedPolicy([crashing_policy])) as server:
        client = client_for(server, "anthropic")

        with pytest.raises(anthropic.InternalServerError) as raised:
            await client.messages.create(
                model=MODEL_IDENTIFIER, max_tokens=64, messages=[{"role": "user", "content": "x"}]
            )

    assert "KeyError" in str(raised.value.api_message)
    assert "in crashing_policy" in str(raised.value.api_message)
    assert [failure.kind for failure in server.journal.failures()] == ["unexpected_exception"]
