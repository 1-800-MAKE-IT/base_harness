"""Unit tests for failed opens, on both built-in providers.

Contract under test (``providers/client_lifecycle.py``, both providers' ``__aenter__``):
- a failed open closes the client it built and leaves the provider unopened, so the
  same provider opens once its credentials are back (the Anthropic client is built and
  then fails the "no credentials at all" check; the Bedrock client is built and then
  fails the SigV4 preflight);
- any client construction failure, such as a malformed base-URL environment variable
  (``httpx2.InvalidURL`` inside the SDK), fails the open with a value-free
  ``ConfigurationError`` naming only the exception type, on all three clients.
No request is sent. The "no credentials at all" case points the platform config
locations at an empty ``tmp_path``, so no real Anthropic profile is ever read.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import pytest
from anthropic import AsyncAnthropic, AsyncAnthropicBedrockMantle

from base_harness.errors import ConfigurationError, ModelAuthenticationError
from base_harness.providers import (
    AnthropicProvider,
    AnthropicProviderSettings,
    BedrockProvider,
    BedrockProviderSettings,
    ModelProvider,
)

type ProviderFactory = Callable[[], ModelProvider]
type ClosableClient = AsyncAnthropic | AsyncAnthropicBedrockMantle


def anthropic_provider() -> ModelProvider:
    return AnthropicProvider(AnthropicProviderSettings(kind="anthropic"))


def bedrock_provider(endpoint: Literal["mantle", "runtime"] = "mantle") -> ModelProvider:
    settings = BedrockProviderSettings(
        kind="bedrock",
        aws_region="us-east-1",
        model_identifier_prefix="anthropic.",
        endpoint=endpoint,
    )

    return BedrockProvider(settings)


def remove_anthropic_credentials(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    # No key, and no profile anywhere: the client is built, then the check fails.
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", "")
    for variable in ("APPDATA", "HOME", "USERPROFILE", "XDG_CONFIG_HOME"):
        monkeypatch.setenv(variable, str(home))


def remove_aws_credentials(monkeypatch: pytest.MonkeyPatch, home: Path) -> None:
    del home
    monkeypatch.delenv("AWS_ACCESS_KEY_ID")
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY")


@dataclass(frozen=True, slots=True)
class FailedOpenCase:
    build_provider: ProviderFactory
    client_class: type[ClosableClient]
    remove_credentials: Callable[[pytest.MonkeyPatch, Path], None]
    restored_variables: dict[str, str]


# ---- A failed open cleans up and allows a retry ----


@pytest.mark.parametrize(
    "case",
    [
        FailedOpenCase(
            anthropic_provider,
            AsyncAnthropic,
            remove_anthropic_credentials,
            {"ANTHROPIC_API_KEY": "fake-anthropic-api-key"},
        ),
        FailedOpenCase(
            bedrock_provider,
            AsyncAnthropicBedrockMantle,
            remove_aws_credentials,
            {"AWS_ACCESS_KEY_ID": "fake-access-key", "AWS_SECRET_ACCESS_KEY": "fake-secret"},
        ),
    ],
    ids=["anthropic", "bedrock"],
)
async def test_a_failed_open_closes_its_client_and_allows_a_retry(
    case: FailedOpenCase, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    closed_clients: list[ClosableClient] = []
    original_close = case.client_class.close

    async def recording_close(client: ClosableClient) -> None:
        closed_clients.append(client)
        await original_close(client)  # type: ignore[arg-type]  # the class matches the client

    monkeypatch.setattr(case.client_class, "close", recording_close)
    case.remove_credentials(monkeypatch, tmp_path)
    provider = case.build_provider()

    with pytest.raises(ModelAuthenticationError):
        await provider.__aenter__()
    assert len(closed_clients) == 1

    for variable, value in case.restored_variables.items():
        monkeypatch.setenv(variable, value)

    async with provider:
        provider.messages()


# ---- Construction failures ----


@pytest.mark.parametrize(
    ("build_provider", "variable"),
    [
        (anthropic_provider, "ANTHROPIC_BASE_URL"),
        (bedrock_provider, "ANTHROPIC_BEDROCK_MANTLE_BASE_URL"),
        (lambda: bedrock_provider("runtime"), "ANTHROPIC_BEDROCK_BASE_URL"),
    ],
    ids=["anthropic", "bedrock_mantle", "bedrock_runtime"],
)
async def test_a_construction_failure_fails_the_open_value_free(
    build_provider: ProviderFactory, variable: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(variable, "http://[::secret")

    with pytest.raises(ConfigurationError) as raised:
        await build_provider().__aenter__()

    assert raised.value.details["failure_type"] == "InvalidURL"
    assert "secret" not in raised.value.render()
