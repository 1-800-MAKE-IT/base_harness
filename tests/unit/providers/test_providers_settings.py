"""Unit tests for the provider settings validators and the ``provider:`` document shape.

Contract under test (``providers/provider_settings.py``):
- the discriminator: the document picks the settings class by ``kind`` and rejects a
  missing or unknown one;
- ``base_url`` must be an http(s) URL with a host, a valid port if any, no query or
  fragment and no whitespace or non-printable character, on both providers, and the
  error never echoes the value;
- price ids must be unique, on both providers;
- ``max_retries`` must lie between ``0`` and ``10``: both bounds are accepted and the
  values just outside are rejected, on both providers.
Data goes through ``config.validate_settings``, the pipeline every YAML file uses.
"""

import pytest
from pydantic import BaseModel

from base_harness.config import validate_settings
from base_harness.errors import ConfigurationValidationError
from base_harness.providers import (
    AnthropicProviderSettings,
    BedrockProviderSettings,
    ProviderSettingsDocument,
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


# ---- The discriminator ----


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


# ---- Unique price ids ----


@pytest.mark.parametrize("kind_fields", [{"kind": "anthropic"}, BEDROCK_REQUIRED])
def test_duplicate_price_ids_are_rejected(kind_fields: dict[str, object]) -> None:
    provider = {**kind_fields, "model_prices": [PRICE, PRICE]}

    assert "model_prices" in rejected_field_paths(provider)


# ---- Max retries ----


@pytest.mark.parametrize(
    ("max_retries", "accepted"), [(0, True), (10, True), (-1, False), (11, False)]
)
@pytest.mark.parametrize("kind_fields", [{"kind": "anthropic"}, BEDROCK_REQUIRED])
def test_max_retries_must_lie_between_zero_and_ten(
    max_retries: int, accepted: bool, kind_fields: dict[str, object]
) -> None:
    provider = {**kind_fields, "max_retries": max_retries}

    if not accepted:
        assert "max_retries" in rejected_field_paths(provider)
        return

    settings = validated_provider(provider)

    assert isinstance(settings, AnthropicProviderSettings | BedrockProviderSettings)
    assert settings.max_retries == max_retries
