"""Unit tests for the provider settings validators and the ``provider:`` document shape.

Contract under test (``providers/provider_settings.py``):
- the discriminator: the document picks the settings class by ``kind`` and rejects a
  missing or unknown one;
- ``base_url`` must be an http(s) URL with a host, a valid port if any, no query or
  fragment and no whitespace or non-printable character, and the error never echoes it;
- both providers apply that rule, reject a repeated price id and bound ``max_retries``.
Data goes through ``config.validate_settings``, the pipeline every YAML file uses; a
rejected value raises the raw ``pydantic.ValidationError``.
"""

import pytest
from pydantic import BaseModel, ValidationError

from base_harness.config import validate_settings
from base_harness.providers import (
    AnthropicProviderSettings,
    BedrockProviderSettings,
    ProviderSettingsDocument,
)

BEDROCK_REQUIRED: dict[str, object] = {
    "kind": "bedrock",
    "aws_region": "us-east-1",
    "model_identifier_prefix": "anthropic.",
    "endpoint": "mantle",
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
    document = validate_settings({"provider": provider}, ProviderSettingsDocument)

    return document.provider


def rejected_field_paths(provider: dict[str, object]) -> str:
    with pytest.raises(ValidationError) as raised:
        validated_provider(provider)

    return ".".join(str(part) for part in raised.value.errors()[0]["loc"])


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
def test_a_malformed_base_url_is_rejected_without_echoing_it(base_url: str) -> None:
    with pytest.raises(ValidationError) as raised:
        validated_provider({"kind": "anthropic", "base_url": base_url})

    assert "base_url" in raised.value.errors()[0]["loc"]
    assert "secret" not in str(raised.value)


# ---- Rules both providers share ----


@pytest.mark.parametrize("kind_fields", [{"kind": "anthropic"}, BEDROCK_REQUIRED])
@pytest.mark.parametrize(
    ("field", "value"),
    [("base_url", "ftp://host"), ("model_prices", [PRICE, PRICE]), ("max_retries", 11)],
)
def test_both_providers_apply_each_shared_rule(
    field: str, value: object, kind_fields: dict[str, object]
) -> None:
    assert field in rejected_field_paths({**kind_fields, field: value})
