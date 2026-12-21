"""Provider settings: where Claude is served, how long to wait, and the provider's prices.

Contract
--------
Public names (all ``HarnessSettings``: strict, frozen, unknown keys rejected):
- ``TimeoutSettings``: ``request_timeout_seconds`` and ``connect_timeout_seconds``
  (both ``> 0``), the only definition of the SDK client timeouts;
  ``client_timeout() -> anthropic.Timeout`` turns them into the SDK clients' ``timeout``.
- ``AnthropicProviderSettings``: ``kind: Literal["anthropic"]`` (required),
  ``base_url``, ``timeouts``, ``max_retries`` and ``model_prices``.
- ``BedrockProviderSettings``: ``kind: Literal["bedrock"]``, ``aws_region`` (non-empty)
  and ``model_identifier_prefix`` (all three required; no fallback to ``AWS_REGION``),
  plus ``endpoint``, ``aws_profile``, ``base_url``, ``timeouts``, ``max_retries``
  (the SDK's own retry count), ``model_identifier_overrides`` and ``model_prices``.
- ``ProviderSettings``: the union of the two, discriminated by ``kind``.
- ``ProviderSettingsDocument``: ``{provider: ProviderSettings}``, the YAML document shape.

Rules:
- Each default is written once, here, as ``Field(default=...)`` or ``default_factory``.
- No settings model has a credential field: credentials come only from SDK chains.
- ``model_prices`` ids and ``model_identifier_overrides`` keys are neutral model ids
  (``ModelIdentifierField``); price ids must be unique and override values non-empty.
- ``base_url``, when set, must be an ``http`` or ``https`` URL with a host, a valid port
  if any, no query or fragment and no whitespace or non-printable characters (checked
  with ``urllib.parse``). ``None`` leaves the endpoint to the SDK's own resolution.
- Validators raise ``ValueError`` stating the rule, never the value.

This module does NOT build SDK clients (the providers do) or read files.
"""

from typing import Annotated, Literal
from urllib.parse import urlsplit

from anthropic import Timeout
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


_ENDPOINT_ADDRESS_SCHEMES = ("http", "https")
_ENDPOINT_ADDRESS_RULE = (
    "base_url must be an http or https URL with a host, a valid port if any, no query or "
    "fragment, and no whitespace or non-printable characters, for example "
    "https://host/path."
)


def _require_endpoint_address(address: str) -> str:
    """Require a well-formed http(s) endpoint address (the message never echoes it)."""
    if not address.isprintable() or any(character.isspace() for character in address):
        raise ValueError(_ENDPOINT_ADDRESS_RULE)

    try:
        parts = urlsplit(address)
        host = parts.hostname
        # Reading the port raises ValueError for a non-numeric or out-of-range port.
        parts.port  # noqa: B018
    except ValueError:
        raise ValueError(_ENDPOINT_ADDRESS_RULE) from None

    if parts.scheme not in _ENDPOINT_ADDRESS_SCHEMES or not host:
        raise ValueError(_ENDPOINT_ADDRESS_RULE)

    if parts.query or parts.fragment:
        raise ValueError(_ENDPOINT_ADDRESS_RULE)

    return address


# Classic aliases (not PEP 695 ``type`` aliases), so Pydantic inlines them and the config
# pipeline's field paths follow them like any annotation.
_UniqueModelPrices = Annotated[
    tuple[ModelPrice, ...], AfterValidator(_require_unique_model_identifiers)
]
_EndpointAddress = Annotated[str, AfterValidator(_require_endpoint_address)]

_MODEL_PRICES_DESCRIPTION = (
    "Prices in USD per million tokens, copied from the provider's pricing page. Empty "
    "means every model is unpriced."
)
_MAX_RETRIES_DESCRIPTION = "Retries the SDK makes for rate limits, overloads and connection errors."


# ---- Timeouts ----


class TimeoutSettings(HarnessSettings):
    """SDK client timeouts, the same on every provider."""

    request_timeout_seconds: float = Field(
        default=600.0,
        gt=0,
        description=(
            "Seconds each read, write or connection-pool wait may take, per operation; not "
            "a cap on a whole request (a stream that keeps sending data never times out)."
        ),
    )
    connect_timeout_seconds: float = Field(
        default=10.0, gt=0, description="Seconds to wait for a connection to the endpoint."
    )

    def client_timeout(self) -> Timeout:
        """Return these timeouts as the SDK clients' ``timeout`` argument."""
        return Timeout(self.request_timeout_seconds, connect=self.connect_timeout_seconds)


# ---- Anthropic API ----


class AnthropicProviderSettings(HarnessSettings):
    """Claude through the Anthropic API (``AsyncAnthropic``)."""

    kind: Literal["anthropic"] = Field(description="The provider kind; always written.")
    base_url: _EndpointAddress | None = Field(
        default=None,
        description=(
            "The endpoint address; None leaves it to the SDK's own resolution: "
            "ANTHROPIC_BASE_URL, then an Anthropic profile's base URL, then the official "
            "endpoint."
        ),
    )
    timeouts: TimeoutSettings = Field(
        default=TimeoutSettings(), description="The default SDK client timeouts."
    )
    max_retries: int = Field(default=2, ge=0, le=10, description=_MAX_RETRIES_DESCRIPTION)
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
    base_url: _EndpointAddress | None = Field(
        default=None,
        description=(
            "The endpoint address; None leaves it to the SDK's own resolution: "
            "ANTHROPIC_BEDROCK_MANTLE_BASE_URL (Mantle) or ANTHROPIC_BEDROCK_BASE_URL "
            "(runtime), then the official Bedrock endpoint for aws_region."
        ),
    )
    timeouts: TimeoutSettings = Field(
        default=TimeoutSettings(), description="The default SDK client timeouts."
    )
    max_retries: int = Field(default=2, ge=0, le=10, description=_MAX_RETRIES_DESCRIPTION)
    model_identifier_overrides: FrozenMapping[
        ModelIdentifierField, Annotated[str, Field(min_length=1)]
    ] = Field(
        default_factory=ImmutableMapping,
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
