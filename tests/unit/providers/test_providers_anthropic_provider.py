"""Unit tests for ``AnthropicProvider``: the client it builds, model ids, and closing.

Contract under test (``providers/anthropic_provider.py``):
- the constructor builds ``AsyncAnthropic`` with the settings' ``base_url``, timeouts
  (``TimeoutSettings.client_timeout``) and ``max_retries``, and ``native_model_identifier``
  is the identity;
- ``async with`` closes the client at the end of the block;
- no credentials at all raise ``ModelAuthenticationError``, which names the variable to set.
The SDK resource's private ``_client`` is the only handle on the built client. No
request is sent: the safety net's fake credentials are enough to build the client.
"""

from pathlib import Path

import pytest
from anthropic import Timeout

from base_harness.errors import ModelAuthenticationError
from base_harness.providers import AnthropicProvider, AnthropicProviderSettings, TimeoutSettings
from base_harness.types import ModelIdentifier

BASE_URL = "http://127.0.0.1:8080/"


async def test_the_client_gets_the_settings_and_the_model_id_is_the_identity() -> None:
    settings = AnthropicProviderSettings(
        kind="anthropic",
        base_url=BASE_URL,
        timeouts=TimeoutSettings(request_timeout_seconds=30.0, connect_timeout_seconds=5.0),
        max_retries=7,
    )

    async with AnthropicProvider(settings) as provider:
        client = provider.messages._client
        model_identifier = provider.native_model_identifier(ModelIdentifier("claude-opus-5-5"))

    assert str(client.base_url) == BASE_URL
    assert client.timeout == Timeout(30.0, connect=5.0)
    assert client.max_retries == 7
    assert model_identifier == "claude-opus-5-5"


async def test_async_with_closes_the_client() -> None:
    async with AnthropicProvider(AnthropicProviderSettings(kind="anthropic")) as provider:
        client = provider.messages._client
        assert not client.is_closed()

    assert client.is_closed()


def test_missing_credentials_name_the_variable_to_set(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path))

    with pytest.raises(ModelAuthenticationError) as raised:
        AnthropicProvider(AnthropicProviderSettings(kind="anthropic"))

    assert "ANTHROPIC_API_KEY" in str(raised.value.hint)
