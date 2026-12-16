"""Integration: each provider, opened against ``FakeClaudeServer``, creates and streams once.

Contract under test (``providers``, end to end with the real SDK clients):
- ``build_model_provider`` turns validated settings into an unopened provider of the
  right kind, opened with ``async with``;
- on each surface (``anthropic``, ``bedrock_mantle``, ``bedrock_runtime``), one
  ``provider.messages().create`` and one ``provider.messages().stream`` reach the
  server; the journal shows the native model id on the wire (identity, the
  ``anthropic.`` prefix, an override) and the expected authorization scheme (Bearer for
  the API key, SigV4 scoped to ``bedrock-mantle`` or ``bedrock``, or a Bedrock bearer
  key, which the provider lets the SDK use instead of SigV4);
- the open SDK client was built with ``max_retries=0`` and the settings' timeouts.
Credentials are the safety net's fake ones; every client targets 127.0.0.1 only.
"""

from collections.abc import Callable
from dataclasses import dataclass

import pytest
from anthropic import Timeout
from anthropic.types import MessageParam

from base_harness.providers import (
    AnthropicProviderSettings,
    BedrockProviderSettings,
    ProviderSettings,
    build_model_provider,
)
from base_harness.testing import FakeClaudeServer, ScriptedPolicy, Surface, text_response
from base_harness.types import ModelIdentifier

NEUTRAL_MODEL = ModelIdentifier("claude-opus-5-5")
RUNTIME_OVERRIDE = "us.anthropic.claude-opus-5-5-v1:0"


@dataclass(frozen=True, slots=True)
class SurfaceCase:
    surface: Surface
    settings_for: Callable[[str], ProviderSettings]
    wire_model: str
    authorization_scheme: str
    signed_service: str | None
    bearer_variable: str | None = None


def bedrock(base_url: str, **fields: object) -> BedrockProviderSettings:
    return BedrockProviderSettings.model_validate(
        {
            "kind": "bedrock",
            "aws_region": "us-east-1",
            "model_identifier_prefix": "anthropic.",
            "base_url": base_url,
            **fields,
        }
    )


CASES = [
    SurfaceCase(
        "anthropic",
        lambda base_url: AnthropicProviderSettings(kind="anthropic", base_url=base_url),
        "claude-opus-5-5",
        "Bearer",
        None,
    ),
    SurfaceCase(
        "bedrock_mantle",
        bedrock,
        "anthropic.claude-opus-5-5",
        "AWS4-HMAC-SHA256",
        "bedrock-mantle",
    ),
    SurfaceCase(
        "bedrock_runtime",
        lambda base_url: bedrock(
            base_url,
            endpoint="runtime",
            model_identifier_overrides={"claude-opus-5-5": RUNTIME_OVERRIDE},
        ),
        RUNTIME_OVERRIDE,
        "AWS4-HMAC-SHA256",
        "bedrock",
    ),
    SurfaceCase(
        "bedrock_mantle",
        bedrock,
        "anthropic.claude-opus-5-5",
        "Bearer",
        None,
        bearer_variable="AWS_BEARER_TOKEN_BEDROCK",
    ),
]


@pytest.mark.parametrize(
    "case",
    CASES,
    ids=["anthropic", "bedrock_mantle", "bedrock_runtime", "bedrock_mantle_bearer_key"],
)
async def test_create_and_stream_through_the_provider(
    case: SurfaceCase, monkeypatch: pytest.MonkeyPatch
) -> None:
    if case.bearer_variable is not None:
        monkeypatch.setenv(case.bearer_variable, "fake-bedrock-api-key")

    policy = ScriptedPolicy([text_response("Created."), text_response("Streamed.")])

    async with FakeClaudeServer(policy) as server:
        settings = case.settings_for(server.base_url_for(case.surface))

        async with build_model_provider(settings) as provider:
            messages = provider.messages()
            wire_model = provider.native_model_identifier(NEUTRAL_MODEL)
            question: list[MessageParam] = [{"role": "user", "content": "Hello"}]

            created = await messages.create(model=wire_model, max_tokens=64, messages=question)
            async with messages.stream(
                model=wire_model, max_tokens=64, messages=question
            ) as stream:
                streamed = await stream.get_final_message()

            # The SDK resource's private ``_client`` is the only handle on the client.
            assert messages._client.max_retries == 0
            assert messages._client.timeout == Timeout(600.0, connect=10.0)

    assert [created.content[0].type, streamed.content[0].type] == ["text", "text"]

    records = server.journal.requests()
    assert [record.surface for record in records] == [case.surface, case.surface]
    assert [record.model_identifier for record in records] == [case.wire_model] * 2
    assert [record.is_streaming for record in records] == [False, True]

    for record in records:
        assert record.authorization is not None
        assert record.authorization.scheme == case.authorization_scheme
        assert record.authorization.signed_service == case.signed_service

    server.journal.assert_no_failures()
