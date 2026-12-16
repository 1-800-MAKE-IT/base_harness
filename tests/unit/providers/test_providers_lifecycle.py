"""Unit tests for the provider lifecycle, on both built-in providers.

Contract under test (``ModelProvider`` lifecycle; ``providers/client_lifecycle.py``):
- ``messages()`` raises ``ConfigurationError`` before the provider is opened, after it
  is closed, and when called from another event loop than the one that opened it;
- a provider is opened at most once: a second open raises ``ConfigurationError`` while
  it is open, after it is closed (closed is terminal), and when two opens run
  concurrently;
- the SDK client is closed when the ``async with`` block exits.
Failed opens are tested in ``test_providers_failed_open.py``. No request is sent:
opening only builds the client (the safety net's tripwire base URL and fake
credentials apply) and runs the credential checks.
"""

import asyncio
from collections.abc import Callable

import pytest

from base_harness.errors import ConfigurationError
from base_harness.providers import (
    AnthropicProvider,
    AnthropicProviderSettings,
    BedrockProvider,
    BedrockProviderSettings,
    ModelProvider,
)

type ProviderFactory = Callable[[], ModelProvider]


def anthropic_provider() -> ModelProvider:
    return AnthropicProvider(AnthropicProviderSettings(kind="anthropic"))


def bedrock_provider() -> ModelProvider:
    settings = BedrockProviderSettings(
        kind="bedrock", aws_region="us-east-1", model_identifier_prefix="anthropic."
    )

    return BedrockProvider(settings)


PROVIDER_FACTORIES = pytest.mark.parametrize(
    "build_provider", [anthropic_provider, bedrock_provider], ids=["anthropic", "bedrock"]
)


async def take_messages(provider: ModelProvider) -> None:
    provider.messages()


# ---- messages() outside the open scope ----


@PROVIDER_FACTORIES
def test_messages_before_opening_raises(build_provider: ProviderFactory) -> None:
    with pytest.raises(ConfigurationError, match="has not been opened"):
        build_provider().messages()


@PROVIDER_FACTORIES
async def test_messages_after_closing_raises(build_provider: ProviderFactory) -> None:
    provider = build_provider()
    async with provider:
        provider.messages()

    with pytest.raises(ConfigurationError, match="has been closed"):
        provider.messages()


@PROVIDER_FACTORIES
async def test_messages_from_another_event_loop_raises(build_provider: ProviderFactory) -> None:
    async with build_provider() as provider:
        with pytest.raises(ConfigurationError, match="another event loop"):
            await asyncio.to_thread(asyncio.run, take_messages(provider))


# ---- Opened at most once ----


@PROVIDER_FACTORIES
async def test_a_provider_is_opened_at_most_once(build_provider: ProviderFactory) -> None:
    provider = build_provider()

    async with provider:
        with pytest.raises(ConfigurationError, match="already been opened"):
            await provider.__aenter__()

    with pytest.raises(ConfigurationError, match="already been opened"):
        await provider.__aenter__()


@PROVIDER_FACTORIES
async def test_concurrent_opens_open_once(build_provider: ProviderFactory) -> None:
    provider = build_provider()

    results = await asyncio.gather(
        provider.__aenter__(), provider.__aenter__(), return_exceptions=True
    )
    await provider.__aexit__(None, None, None)

    assert results[0] is provider
    assert isinstance(results[1], ConfigurationError)


# ---- Closing ----


@PROVIDER_FACTORIES
async def test_the_sdk_client_is_closed_on_exit(build_provider: ProviderFactory) -> None:
    async with build_provider() as provider:
        messages = provider.messages()
        # The SDK resource's private ``_client`` is the only handle on the client.
        assert not messages._client.is_closed()

    assert messages._client.is_closed()
