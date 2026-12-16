"""Unit tests for ``BedrockProvider``: the credential preflight, ids and error translation.

Contract under test (``providers/bedrock_provider.py``, ``providers/bedrock_credentials.py``):
- with SigV4 and no AWS credentials, opening raises ``ModelAuthenticationError`` (the
  preflight's fresh ``boto3.Session`` finds none), on both endpoints; a missing
  ``aws_profile`` (botocore ``ProfileNotFound``) does too;
- a bearer key skips the preflight: Mantle reads ``AWS_BEARER_TOKEN_BEDROCK`` or
  ``ANTHROPIC_AWS_API_KEY``, runtime reads ``AWS_BEARER_TOKEN_BEDROCK``;
- on runtime, a bearer key together with ``aws_profile`` raises ``ConfigurationError``;
- ``native_model_identifier``: the override when present, else the prefix plus the id;
- ``translate_provider_error``: a ``BotoCoreError``, a botocore ``ClientError`` and the
  SDK's exact missing-credentials ``RuntimeError`` become a value-free
  ``ModelAuthenticationError`` (the error's text is never echoed); any other exception
  (a subclass with the same text included) returns ``None``.
No test relies on the SDK's cached boto3 session: no request is ever sent here.
"""

from typing import Literal

import pytest
from botocore.exceptions import (  # type: ignore[import-untyped]  # untyped
    ClientError,
    CredentialRetrievalError,
)

from base_harness.errors import ConfigurationError, ModelAuthenticationError
from base_harness.providers import BedrockProvider, BedrockProviderSettings
from base_harness.types import ModelIdentifier

type Endpoint = Literal["mantle", "runtime"]

SDK_MESSAGE = "Could not resolve AWS credentials from session"
FAKE_BEARER_KEY = "fake-bedrock-api-key"
SECRET = "FAKE-SECRET-VALUE"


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


def remove_aws_keys(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AWS_ACCESS_KEY_ID")
    monkeypatch.delenv("AWS_SECRET_ACCESS_KEY")


class CustomRuntimeError(RuntimeError):
    pass


# ---- Credential preflight ----


@pytest.mark.parametrize("endpoint", ["mantle", "runtime"])
async def test_sigv4_without_aws_credentials_raises_on_open(
    endpoint: Endpoint, monkeypatch: pytest.MonkeyPatch
) -> None:
    remove_aws_keys(monkeypatch)

    with pytest.raises(ModelAuthenticationError) as raised:
        await BedrockProvider(bedrock_settings(endpoint)).__aenter__()

    assert raised.value.hint is not None
    assert "AWS credential chain" in raised.value.hint
    assert raised.value.details["provider_name"] == "bedrock"


async def test_a_missing_aws_profile_raises_on_open() -> None:
    provider = BedrockProvider(bedrock_settings(aws_profile="no-such-profile"))

    with pytest.raises(ModelAuthenticationError, match="ProfileNotFound"):
        await provider.__aenter__()


@pytest.mark.parametrize(
    ("endpoint", "bearer_variable"),
    [
        ("mantle", "AWS_BEARER_TOKEN_BEDROCK"),
        ("mantle", "ANTHROPIC_AWS_API_KEY"),
        ("runtime", "AWS_BEARER_TOKEN_BEDROCK"),
    ],
)
async def test_a_bearer_key_skips_the_preflight(
    endpoint: Endpoint, bearer_variable: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    remove_aws_keys(monkeypatch)
    monkeypatch.setenv(bearer_variable, FAKE_BEARER_KEY)

    async with BedrockProvider(bedrock_settings(endpoint)) as provider:
        provider.messages()


async def test_runtime_bearer_key_with_aws_profile_raises_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AWS_BEARER_TOKEN_BEDROCK", FAKE_BEARER_KEY)
    provider = BedrockProvider(bedrock_settings("runtime", aws_profile="any-profile"))

    with pytest.raises(ConfigurationError) as raised:
        await provider.__aenter__()

    assert raised.value.details["provider_name"] == "bedrock"


# ---- Model ids ----


def test_native_model_identifier_uses_the_override_else_the_prefix() -> None:
    provider = BedrockProvider(bedrock_settings())

    assert provider.native_model_identifier(ModelIdentifier("claude-haiku-4-5")) == (
        "arn:aws:bedrock:profile/haiku"
    )
    assert provider.native_model_identifier(ModelIdentifier("claude-opus-5-5")) == (
        "global.anthropic.claude-opus-5-5"
    )


# ---- Error translation ----


@pytest.mark.parametrize(
    "error",
    [
        CredentialRetrievalError(provider="custom-process", error_msg=SECRET),
        ClientError({"Error": {"Code": "AccessDenied", "Message": SECRET}}, "AssumeRole"),
        RuntimeError(SDK_MESSAGE),
    ],
    ids=["botocore-error", "botocore-client-error", "sdk-runtime-error"],
)
def test_credential_errors_translate_to_value_free_authentication_errors(
    error: Exception,
) -> None:
    translated = BedrockProvider(bedrock_settings()).translate_provider_error(error)

    assert isinstance(translated, ModelAuthenticationError)
    assert translated.details["provider_name"] == "bedrock"
    assert SECRET not in translated.render()


@pytest.mark.parametrize(
    "error",
    [RuntimeError("Event loop is closed"), CustomRuntimeError(SDK_MESSAGE), ValueError()],
    ids=["other-runtime-error", "runtime-error-subclass", "value-error"],
)
def test_other_errors_are_not_translated(error: Exception) -> None:
    assert BedrockProvider(bedrock_settings()).translate_provider_error(error) is None
