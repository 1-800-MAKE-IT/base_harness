"""Provider settings: where Claude is served, how long to wait, and the provider's prices.

Contract
--------
Public names (all ``HarnessSettings``: strict, frozen, unknown keys rejected):
- ``TimeoutSettings``: ``request_timeout_seconds`` and ``connect_timeout_seconds``
  (both ``> 0``). These fields are the only definition of the SDK client timeouts.
- ``AnthropicProviderSettings``: ``kind: Literal["anthropic"]`` (required),
  ``base_url``, ``timeouts`` and ``model_prices``.
- ``BedrockProviderSettings``: ``kind: Literal["bedrock"]``, ``aws_region`` (non-empty)
  and ``model_identifier_prefix`` (all three required; there is no fallback to the
  ``AWS_REGION`` variable), plus ``endpoint``, ``aws_profile``, ``base_url``,
  ``timeouts``, ``model_identifier_overrides`` and ``model_prices``.
- ``ProviderSettings``: the union of the two, discriminated by ``kind``.
- ``ProviderSettingsDocument``: ``{provider: ProviderSettings}``, the YAML document
  shape (``provider: {kind: ..., ...}``), always loaded through the config loaders.

Rules:
- Every default is defined once, here, as ``Field(default=..., description=...)``;
  nothing else restates it. Fields with no universally correct value are required.
- No settings model has a credential field: credentials are secrets, not configuration,
  and come only from the SDK and AWS credential chains.
- ``model_prices`` ids and ``model_identifier_overrides`` keys are neutral model ids
  (``ModelIdentifierField``); price ids must be unique and override values non-empty.
- ``base_url``, when set, must be an ``http`` or ``https`` URL with a non-empty host and
  no query or fragment (checked with ``urllib.parse``), so a malformed URL fails here
  instead of inside the SDK client constructor.
- Validators raise ``ValueError`` stating the rule, never the value.

This module does NOT build SDK clients (the providers do) or read files (the config
loaders and ``provider_presets.py`` do).
"""

from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, Field

from base_harness.config import FrozenMapping, HarnessSettings, ImmutableMapping
from base_harness.providers.model_pricing import ModelPrice
from base_harness.types import ModelIdentifierField

# ---- Shared field rules ----


def _require_unique_model_identifiers(prices: tuple[ModelPrice, ...]) -> tuple[ModelPrice, ...]:
    """Reject a price list that names one model twice (the message states the rule only)."""
    identifiers = [price.model_identifier for price in prices]

    if len(set(identifiers)) != len(identifiers):
        raise ValueError("model_prices must list each model_identifier at most once.")

    return prices


_ENDPOINT_URL_SCHEMES = ("http", "https")
_ENDPOINT_URL_RULE = (
    "base_url must be an http or https URL with a host and no query or fragment, for "
    "example https://host/path."
)


def _require_endpoint_url(url: str) -> str:
    """Require an http(s) URL with a host and no query or fragment (the message never echoes it)."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        raise ValueError(_ENDPOINT_URL_RULE) from None

    if parts.scheme not in _ENDPOINT_URL_SCHEMES or not host or parts.query or parts.fragment:
        raise ValueError(_ENDPOINT_URL_RULE)

    return url


# Classic aliases (not PEP 695 ``type`` aliases), so Pydantic inlines them and the config
# pipeline's field paths follow them like any annotation.
_UniqueModelPrices = Annotated[
    tuple[ModelPrice, ...], AfterValidator(_require_unique_model_identifiers)
]
_EndpointUrl = Annotated[str, AfterValidator(_require_endpoint_url)]

_MODEL_PRICES_DESCRIPTION = (
    "Prices in USD per million tokens, copied from the provider's pricing page. Empty "
    "means every model is unpriced."
)
_BASE_URL_DESCRIPTION = "The endpoint URL; None means the provider's official endpoint."


# ---- Timeouts ----


class TimeoutSettings(HarnessSettings):
    """SDK client timeouts, the same on every provider."""

    request_timeout_seconds: float = Field(
        default=600.0, gt=0, description="Seconds to wait for a whole model request."
    )
    connect_timeout_seconds: float = Field(
        default=10.0, gt=0, description="Seconds to wait for a connection to the endpoint."
    )


# ---- Anthropic API ----


class AnthropicProviderSettings(HarnessSettings):
    """Claude through the Anthropic API (``AsyncAnthropic``)."""

    kind: Literal["anthropic"] = Field(description="The provider kind; always written.")
    base_url: _EndpointUrl | None = Field(default=None, description=_BASE_URL_DESCRIPTION)
    timeouts: TimeoutSettings = Field(
        default=TimeoutSettings(), description="The default SDK client timeouts."
    )
    model_prices: _UniqueModelPrices = Field(default=(), description=_MODEL_PRICES_DESCRIPTION)


# ---- Amazon Bedrock ----


class BedrockProviderSettings(HarnessSettings):
    """Claude through Amazon Bedrock, on the Mantle or the bedrock-runtime endpoint."""

    kind: Literal["bedrock"] = Field(description="The provider kind; always written.")
    aws_region: str = Field(
        min_length=1, description="The AWS region; required, never read from AWS_REGION."
    )
    model_identifier_prefix: str = Field(
        description=(
            "Prepended to a neutral id to form the Bedrock model id, for example "
            "'anthropic.' or 'global.anthropic.'."
        )
    )
    endpoint: Literal["mantle", "runtime"] = Field(
        default="mantle",
        description="'mantle' (AsyncAnthropicBedrockMantle) or 'runtime' (AsyncAnthropicBedrock).",
    )
    aws_profile: str | None = Field(
        default=None, description="The AWS profile; None means the default AWS credential chain."
    )
    base_url: _EndpointUrl | None = Field(
        default=None,
        description="The endpoint URL; None means the official Bedrock endpoint for aws_region.",
    )
    timeouts: TimeoutSettings = Field(
        default=TimeoutSettings(), description="The default SDK client timeouts."
    )
    model_identifier_overrides: FrozenMapping[
        ModelIdentifierField, Annotated[str, Field(min_length=1)]
    ] = Field(
        default=ImmutableMapping(),
        description=(
            "A neutral id mapped to a native id, an inference profile id or an ARN. A model "
            "without an entry uses model_identifier_prefix."
        ),
    )
    model_prices: _UniqueModelPrices = Field(default=(), description=_MODEL_PRICES_DESCRIPTION)


# ---- The union and the document ----

ProviderSettings = Annotated[
    AnthropicProviderSettings | BedrockProviderSettings, Field(discriminator="kind")
]


class ProviderSettingsDocument(HarnessSettings):
    """The YAML document shape of a provider config file: ``provider: {kind: ..., ...}``."""

    provider: ProviderSettings = Field(description="The provider settings, chosen by kind.")
