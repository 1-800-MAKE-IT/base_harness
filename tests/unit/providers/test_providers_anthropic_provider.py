"""Unit tests for ``AnthropicProvider``: the credential check at open, ids and errors.

Contract under test (``providers/anthropic_provider.py``):
- opening raises ``ModelAuthenticationError`` (hint naming ``ANTHROPIC_API_KEY``) when
  - the key is removed and the safety net's empty config directory holds no profile
    (the SDK raises ``CredentialsError`` at construction);
  - ``ANTHROPIC_PROFILE`` names a profile that does not exist (``CredentialsError``);
  - no credential source exists at all (no config directory set, no default profile),
    so the client's ``api_key``, ``auth_token`` and ``credentials`` are all ``None``;
- ``native_model_identifier`` is the identity;
- ``translate_provider_error`` always returns ``None``.
Every environment change goes through ``monkeypatch`` inside the safety net; the "no
source at all" case points the platform config locations at an empty ``tmp_path``, so
no real profile is ever read.
"""

from pathlib import Path

import pytest

from base_harness.errors import ModelAuthenticationError
from base_harness.providers import AnthropicProvider, AnthropicProviderSettings
from base_harness.types import ModelIdentifier

SETTINGS = AnthropicProviderSettings(kind="anthropic")


def without_any_credential_source(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    # An empty ANTHROPIC_CONFIG_DIR is ignored by the SDK, which then looks under the
    # platform locations: point all of them at an empty directory.
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", "")
    for variable in ("APPDATA", "HOME", "USERPROFILE", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(variable, str(home))


@pytest.mark.parametrize("scenario", ["empty-config-directory", "bad-profile", "no-source-at-all"])
async def test_missing_credentials_raise_model_authentication_error_on_open(
    scenario: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY")

    if scenario == "bad-profile":
        monkeypatch.setenv("ANTHROPIC_PROFILE", "no-such-profile")
    if scenario == "no-source-at-all":
        without_any_credential_source(monkeypatch, tmp_path)

    provider = AnthropicProvider(SETTINGS)

    with pytest.raises(ModelAuthenticationError) as raised:
        await provider.__aenter__()

    assert raised.value.hint is not None
    assert "ANTHROPIC_API_KEY" in raised.value.hint
    assert raised.value.details["provider_name"] == "anthropic"


def test_native_model_identifier_is_the_identity() -> None:
    model = ModelIdentifier("claude-opus-5-5")

    assert AnthropicProvider(SETTINGS).native_model_identifier(model) == "claude-opus-5-5"


def test_translate_provider_error_returns_none() -> None:
    error = RuntimeError("Could not resolve AWS credentials from session")

    assert AnthropicProvider(SETTINGS).translate_provider_error(error) is None
