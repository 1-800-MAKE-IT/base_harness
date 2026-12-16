"""Unit tests for the provider settings models and the ``provider:`` document shape.

Contract under test (``providers/provider_settings.py``):
- ``kind`` is required on both provider settings; the document picks the settings class
  by ``kind`` and rejects an unknown one;
- Bedrock ``aws_region`` and ``model_identifier_prefix`` are required, with no fallback
  to the ``AWS_REGION`` variable (the safety net sets it, so a fallback would show);
  ``aws_region`` must not be empty;
- ``model_identifier_overrides`` keys and ``model_prices`` ids follow the neutral-id
  allow-list; override values must not be empty; price ids must be unique;
- ``base_url`` must be an http(s) URL with a host, a valid port if any, no query or
  fragment and no whitespace or non-printable character, on both providers, and the
  error never echoes the value;
- both timeouts must be ``> 0``;
- no settings model has a credential field.
Data goes through ``config.validate_settings``, the pipeline every YAML file uses.
"""

import pytest
from pydantic import BaseModel

from base_harness.config import validate_settings
from base_harness.errors import ConfigurationValidationError
from base_harness.providers import (
    AnthropicProviderSettings,
    BedrockProviderSettings,
    ModelPrice,
    ProviderSettingsDocument,
    TimeoutSettings,
)

SOURCE = "test-provider.yaml"

BEDROCK_REQUIRED: dict[str, object] = {
    "kind": "bedrock",
    "aws_region": "us-east-1",
    "model_identifier_prefix": "anthropic.",
}

PRICE: dict[str, object] = {
    "model_identifier": "claude-opus-5-5",
    "input_per_million": 1,
    "output_per_million": 2,
    "cache_write_five_minutes_per_million": 3,
    "cache_write_one_hour_per_million": 4,
    "cache_read_per_million": 4,
}


def validated_provider(provider: dict[str, object]) -> object:
    document = validate_settings(
        {"provider": provider}, ProviderSettingsDocument, source_description=SOURCE
    )

    return document.provider


def rejected_field_paths(provider: dict[str, object]) -> str:
    with pytest.raises(ConfigurationValidationError) as raised:
        validated_provider(provider)

    return str(raised.value.details["field_paths"])


# ---- Kind and the document shape ----


@pytest.mark.parametrize(
    ("provider", "settings_type"),
    [
        ({"kind": "anthropic"}, AnthropicProviderSettings),
        (BEDROCK_REQUIRED, BedrockProviderSettings),
    ],
)
def test_the_document_picks_the_settings_class_by_kind(
    provider: dict[str, object], settings_type: type[BaseModel]
) -> None:
    assert type(validated_provider(provider)) is settings_type


@pytest.mark.parametrize("provider", [{}, {"kind": "openai"}])
def test_a_missing_or_unknown_kind_is_rejected(provider: dict[str, object]) -> None:
    assert rejected_field_paths(provider).startswith("provider")


# ---- Bedrock required fields ----


@pytest.mark.parametrize("missing_field", ["aws_region", "model_identifier_prefix"])
def test_bedrock_region_and_prefix_are_required_without_environment_fallback(
    missing_field: str,
) -> None:
    provider = {key: value for key, value in BEDROCK_REQUIRED.items() if key != missing_field}

    assert missing_field in rejected_field_paths(provider)


def test_bedrock_region_must_not_be_empty() -> None:
    assert "aws_region" in rejected_field_paths({**BEDROCK_REQUIRED, "aws_region": ""})


# ---- Neutral ids, override values and unique prices ----


@pytest.mark.parametrize(
    "provider",
    [
        {**BEDROCK_REQUIRED, "model_identifier_overrides": {"anthropic.claude-opus-5-5": "x"}},
        {**BEDROCK_REQUIRED, "model_prices": [{**PRICE, "model_identifier": "Claude:Opus"}]},
        {"kind": "anthropic", "model_prices": [{**PRICE, "model_identifier": "anthropic.x"}]},
    ],
    ids=["override-key", "bedrock-price-id", "anthropic-price-id"],
)
def test_override_keys_and_price_ids_must_be_neutral_ids(provider: dict[str, object]) -> None:
    rejected_field_paths(provider)


def test_override_values_must_not_be_empty() -> None:
    provider = {**BEDROCK_REQUIRED, "model_identifier_overrides": {"claude-opus-5-5": ""}}

    assert "model_identifier_overrides" in rejected_field_paths(provider)


@pytest.mark.parametrize("kind_fields", [{"kind": "anthropic"}, BEDROCK_REQUIRED])
def test_duplicate_price_ids_are_rejected(kind_fields: dict[str, object]) -> None:
    provider = {**kind_fields, "model_prices": [PRICE, PRICE]}

    assert "model_prices" in rejected_field_paths(provider)


# ---- Base URL ----


@pytest.mark.parametrize(
    "base_url", ["http://127.0.0.1:8080", "https://bedrock-mantle.example.com/anthropic"]
)
@pytest.mark.parametrize("kind_fields", [{"kind": "anthropic"}, BEDROCK_REQUIRED])
def test_an_http_base_url_with_a_host_is_accepted(
    base_url: str, kind_fields: dict[str, object]
) -> None:
    settings = validated_provider({**kind_fields, "base_url": base_url})

    assert isinstance(settings, AnthropicProviderSettings | BedrockProviderSettings)
    assert settings.base_url == base_url


@pytest.mark.parametrize(
    "base_url",
    [
        "ftp://secret-host",
        "secret-host:8080",
        "http://",
        "http://secret-host/?key=secret",
        "http://secret-host/#secret",
        "http://[::secret",
        "http://secret-host:port/",
        "http://secret-host:99999/",
        "http://secret host/",
        "http://secret-host/\x7f",
    ],
)
@pytest.mark.parametrize("kind_fields", [{"kind": "anthropic"}, BEDROCK_REQUIRED])
def test_a_malformed_base_url_is_rejected_without_echoing_it(
    base_url: str, kind_fields: dict[str, object]
) -> None:
    with pytest.raises(ConfigurationValidationError) as raised:
        validated_provider({**kind_fields, "base_url": base_url})

    assert "base_url" in str(raised.value.details["field_paths"])
    assert "secret" not in raised.value.message


# ---- Timeouts ----


@pytest.mark.parametrize("field_name", ["request_timeout_seconds", "connect_timeout_seconds"])
def test_timeouts_must_be_positive(field_name: str) -> None:
    with pytest.raises(ConfigurationValidationError):
        validate_settings({field_name: 0}, TimeoutSettings, source_description=SOURCE)


# ---- No credentials in configuration ----


def test_no_settings_model_has_a_credential_field() -> None:
    credential_words = ("key", "secret", "token", "password", "credential")
    settings_types: list[type[BaseModel]] = [
        AnthropicProviderSettings,
        BedrockProviderSettings,
        TimeoutSettings,
        ModelPrice,
        ProviderSettingsDocument,
    ]

    field_names = [name for model in settings_types for name in model.model_fields]

    assert not [name for name in field_names if any(word in name for word in credential_words)]
