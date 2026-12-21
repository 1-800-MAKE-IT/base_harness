"""Unit tests for ``BedrockProvider``: the client class per endpoint, model ids and errors.

Contract under test (``providers/bedrock_provider.py``, ``providers/bedrock_errors.py``):
- ``endpoint: mantle`` builds ``AsyncAnthropicBedrockMantle`` and ``endpoint: runtime``
  builds ``AsyncAnthropicBedrock``, each with the settings' ``aws_profile``, and
  ``async with`` closes it;
- ``native_model_identifier``: the override when present, else the prefix plus the id;
- ``translate_provider_error`` turns the SDK's missing-credentials ``RuntimeError``
  into ``ModelAuthenticationError`` whose details carry the per-endpoint provider name.
The SDK resource's private ``_client`` is the only handle on the built client. No
request is sent: the safety net's fake AWS credentials are enough to build the client.
"""

from typing import Literal

import pytest
from anthropic import AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle

from base_harness.errors import ModelAuthenticationError
from base_harness.providers import BedrockProvider, BedrockProviderSettings
from base_harness.types import ModelIdentifier

type Endpoint = Literal["mantle", "runtime"]

# The exact text of the SDK's RuntimeError (anthropic/lib/aws/_auth.py).
CLIENT_MISSING_CREDENTIALS_MESSAGE = "Could not resolve AWS credentials from session"


def bedrock_settings(
    endpoint: Endpoint = "mantle", *, aws_profile: str | None = None
) -> BedrockProviderSettings:
    return BedrockProviderSettings(
        kind="bedrock",
        aws_region="us-east-1",
        model_identifier_prefix="global.anthropic.",
        endpoint=endpoint,
        aws_profile=aws_profile,
        model_identifier_overrides={"claude-haiku-4-5": "arn:aws:bedrock:profile/haiku"},
    )


@pytest.mark.parametrize(
    ("endpoint", "client_class"),
    [("mantle", AsyncAnthropicBedrockMantle), ("runtime", AsyncAnthropicBedrock)],
)
async def test_each_endpoint_builds_its_client_class(
    endpoint: Endpoint, client_class: type[AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock]
) -> None:
    settings = bedrock_settings(endpoint, aws_profile="fake-profile")

    async with BedrockProvider(settings) as provider:
        client = provider.messages._client
        # Neither client class subclasses the other, so isinstance pins the exact class.
        assert isinstance(client, client_class)
        assert client.aws_profile == "fake-profile"

    assert client.is_closed()


async def test_native_model_identifier_uses_the_override_else_the_prefix() -> None:
    async with BedrockProvider(bedrock_settings()) as provider:
        haiku = provider.native_model_identifier(ModelIdentifier("claude-haiku-4-5"))
        opus = provider.native_model_identifier(ModelIdentifier("claude-opus-5-5"))

    assert haiku == "arn:aws:bedrock:profile/haiku"
    assert opus == "global.anthropic.claude-opus-5-5"


async def test_the_missing_credentials_runtime_error_translates_to_authentication_error() -> None:
    error = RuntimeError(CLIENT_MISSING_CREDENTIALS_MESSAGE)

    async with BedrockProvider(bedrock_settings()) as provider:
        translated = provider.translate_provider_error(error)

    assert isinstance(translated, ModelAuthenticationError)
    assert translated.details["provider_name"] == "bedrock_mantle"
