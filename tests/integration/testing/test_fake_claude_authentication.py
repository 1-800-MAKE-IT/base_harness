"""Integration: the fake server proves the real SDK authenticated each surface correctly.

Contract under test
-------------------
- On every surface, the SDK's default authentication is accepted: ``Authorization:
  Bearer`` with the fake API key on ``anthropic``, SigV4 with the dummy AWS keys on both
  Bedrock surfaces. The journal keeps only the scheme: no key, token, credential scope
  or signature appears anywhere in the recorded request.
- ``anthropic`` also accepts an ``x-api-key`` header alone (recorded as the
  ``x-api-key`` scheme, value not kept) and refuses SigV4 with 401, surfacing as
  ``anthropic.AuthenticationError``.
- A request with no credentials is refused without consulting the policy: 401 on
  ``anthropic``, 403 (``anthropic.PermissionDeniedError``) on Bedrock Mantle (the
  bedrock-runtime client cannot send one; the unit tests cover that surface).
- On both Bedrock surfaces, a request signed for another region is refused with 403
  naming both regions, and a Bedrock API key (``api_key=``, sent as Bearer) is accepted.
"""

import anthropic
import pytest
from anthropic import AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.types import Message

from base_harness.testing import FakeClaudeServer, ScriptedPolicy, Surface, text_response
from base_harness.testing.environment import FAKE_ACCESS_KEY_IDENTIFIER, FAKE_ANTHROPIC_API_KEY

MODEL_IDENTIFIER = "claude-opus-5-5"
FAKE_BEDROCK_API_KEY = "fake-bedrock-api-key"
BEDROCK_SURFACES = ("bedrock_mantle", "bedrock_runtime")

type BedrockClient = AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock
type ClaudeClient = anthropic.AsyncAnthropic | BedrockClient
type ExtraHeaders = dict[str, str | anthropic.Omit]


def omitted_authorization() -> ExtraHeaders:
    """Request headers that make the SDK send no ``Authorization`` header."""
    return {"Authorization": anthropic.omit}


async def send_one(client: ClaudeClient, *, extra_headers: ExtraHeaders | None = None) -> Message:
    return await client.messages.create(
        model=MODEL_IDENTIFIER,
        max_tokens=64,
        messages=[{"role": "user", "content": "x"}],
        extra_headers=extra_headers,
    )


def build_client(server: FakeClaudeServer, surface: Surface) -> ClaudeClient:
    if surface == "anthropic":
        return anthropic.AsyncAnthropic(base_url=server.base_url_for(surface), max_retries=0)

    return build_bedrock_client(server, surface)


def build_bedrock_client(
    server: FakeClaudeServer,
    surface: Surface,
    *,
    aws_region: str = "us-east-1",
    api_key: str | None = None,
    skip_auth: bool = False,
) -> BedrockClient:
    base_url = server.base_url_for(surface)

    if surface == "bedrock_mantle":
        return AsyncAnthropicBedrockMantle(
            base_url=base_url,
            aws_region=aws_region,
            api_key=api_key,
            skip_auth=skip_auth,
            max_retries=0,
        )

    return AsyncAnthropicBedrock(
        base_url=base_url, aws_region=aws_region, api_key=api_key, max_retries=0
    )


# ---- Accepted ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("surface", "expected_scheme"),
    [
        ("anthropic", "Bearer"),
        ("bedrock_mantle", "AWS4-HMAC-SHA256"),
        ("bedrock_runtime", "AWS4-HMAC-SHA256"),
    ],
)
async def test_default_authentication_is_accepted_and_never_recorded(
    surface: Surface, expected_scheme: str
) -> None:
    async with FakeClaudeServer(ScriptedPolicy([text_response("ok")])) as server:
        client = build_client(server, surface)
        message = await send_one(client)
        await client.close()

    recorded = server.journal.last()
    recorded_text = repr(recorded)

    assert message.stop_reason == "end_turn"
    assert recorded.authorization_scheme == expected_scheme
    for secret_fragment in (
        FAKE_ANTHROPIC_API_KEY,
        FAKE_ACCESS_KEY_IDENTIFIER,
        "Credential=",
        "Signature=",
        "aws4_request",
    ):
        assert secret_fragment not in recorded_text


async def test_api_key_header_alone_is_accepted_by_the_anthropic_api() -> None:
    headers = {**omitted_authorization(), "x-api-key": FAKE_ANTHROPIC_API_KEY}

    async with FakeClaudeServer(ScriptedPolicy([text_response("ok")])) as server:
        client = build_client(server, "anthropic")
        message = await send_one(client, extra_headers=headers)
        await client.close()

    recorded = server.journal.last()
    assert message.stop_reason == "end_turn"
    assert recorded.authorization_scheme == "x-api-key"
    assert FAKE_ANTHROPIC_API_KEY not in repr(recorded)


@pytest.mark.parametrize("surface", BEDROCK_SURFACES)
async def test_bedrock_api_key_is_accepted(surface: Surface) -> None:
    async with FakeClaudeServer(ScriptedPolicy([text_response("ok")])) as server:
        client = build_bedrock_client(server, surface, api_key=FAKE_BEDROCK_API_KEY)
        message = await send_one(client)
        await client.close()

    assert message.stop_reason == "end_turn"
    assert server.journal.last().authorization_scheme == "Bearer"


# ---- Refused -------------------------------------------------------------------------------


async def test_sigv4_is_refused_by_the_anthropic_api() -> None:
    async with FakeClaudeServer(ScriptedPolicy([text_response("unused")])) as server:
        misdirected = AsyncAnthropicBedrockMantle(
            base_url=server.base_url_for("anthropic"), aws_region="us-east-1", max_retries=0
        )

        with pytest.raises(anthropic.AuthenticationError, match="SigV4"):
            await send_one(misdirected)

        await misdirected.close()

    assert server.journal.last().surface == "anthropic"


@pytest.mark.parametrize(
    ("surface", "expected_exception"),
    [
        ("anthropic", anthropic.AuthenticationError),
        ("bedrock_mantle", anthropic.PermissionDeniedError),
    ],
)
async def test_missing_credentials_are_refused(
    surface: Surface, expected_exception: type[anthropic.APIStatusError]
) -> None:
    policy = ScriptedPolicy([text_response("unused")])

    async with FakeClaudeServer(policy) as server:
        if surface == "anthropic":
            client: ClaudeClient = build_client(server, surface)
        else:
            client = build_bedrock_client(server, surface, skip_auth=True)

        with pytest.raises(expected_exception):
            await send_one(client, extra_headers=omitted_authorization())

        await client.close()

    assert server.journal.last().authorization_scheme is None
    assert policy.remaining_count == 1


@pytest.mark.parametrize("surface", BEDROCK_SURFACES)
async def test_request_signed_for_another_region_is_refused(surface: Surface) -> None:
    async with FakeClaudeServer(ScriptedPolicy([text_response("unused")])) as server:
        client = build_bedrock_client(server, surface, aws_region="eu-west-1")

        with pytest.raises(anthropic.PermissionDeniedError) as raised:
            await send_one(client)

        await client.close()

    assert "'eu-west-1'" in str(raised.value.api_message)
    assert "'us-east-1'" in str(raised.value.api_message)
