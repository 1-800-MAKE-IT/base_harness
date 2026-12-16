"""``BedrockProvider``: Claude through Amazon Bedrock, on the Mantle or the runtime endpoint.

Contract
--------
``class BedrockProvider(settings: BedrockProviderSettings)`` implements
``ModelProvider`` with ``provider_name = "bedrock"``:
- ``__aenter__`` opens through ``ClientLifecycle.open`` (``client_lifecycle.py``):
  - it builds ``AsyncAnthropicBedrockMantle`` (``endpoint: mantle``) or
    ``AsyncAnthropicBedrock`` (``endpoint: runtime``) through
    ``client_construction_options``, in the running event loop, always passing
    ``aws_region`` and ``aws_profile`` (``None`` is the SDK's own default, the default
    AWS credential chain). **Any** construction exception becomes a value-free
    ``ConfigurationError`` (for example a Bedrock API key together with
    ``aws_profile`` on runtime, or a malformed base-URL environment variable);
  - then the **credential preflight** (``preflight_bedrock_credentials``) runs in a
    worker thread. It mirrors the SDK's own choice of authentication: both clients set
    ``client.api_key`` exactly when they will send a bearer key instead of signing
    with SigV4 (verified in the anthropic 2.20.0 source: Mantle reads
    ``AWS_BEARER_TOKEN_BEDROCK`` or ``ANTHROPIC_AWS_API_KEY`` unless ``aws_profile`` is
    set; runtime reads ``AWS_BEARER_TOKEN_BEDROCK``). An empty bearer key fails; with
    SigV4 a fresh ``boto3.Session`` must resolve credentials, deferred ones included;
  - a failed open closes the client it built and leaves the provider unopened.
- ``__aexit__`` closes the client; the provider cannot be opened again.
- ``messages()`` returns the open client's ``AsyncMessages``; lifecycle misuse raises
  ``ConfigurationError``.
- ``native_model_identifier(model)``: the override for ``model`` when
  ``model_identifier_overrides`` has one, else ``model_identifier_prefix + model``.
- ``translate_provider_error``: botocore credential errors and the SDK's
  missing-credentials ``RuntimeError`` become ``ModelAuthenticationError``; anything
  else returns ``None`` (``bedrock_credentials.py``).
- ``price_table`` is built from ``settings.model_prices``.

This module does NOT retry, build requests or translate SDK exceptions (``models``
does).
"""

import asyncio
from types import TracebackType
from typing import Self

from anthropic import AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.resources.messages import AsyncMessages

from base_harness.errors import ConfigurationError, ModelError
from base_harness.providers.bedrock_credentials import (
    BEDROCK_PROVIDER_NAME,
    preflight_bedrock_credentials,
    translate_bedrock_error,
)
from base_harness.providers.client_construction_options import client_construction_options
from base_harness.providers.client_lifecycle import ClientLifecycle
from base_harness.providers.model_pricing import PriceTable
from base_harness.providers.provider_settings import BedrockProviderSettings
from base_harness.types import ModelIdentifier

type BedrockClient = AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock

_CONSTRUCTION_HINT = (
    "Check aws_region, aws_profile, base_url and endpoint in the bedrock provider settings "
    "and, when base_url is not set, ANTHROPIC_BEDROCK_MANTLE_BASE_URL (Mantle) or "
    "ANTHROPIC_BEDROCK_BASE_URL (runtime). On the runtime endpoint a Bedrock API key "
    "(AWS_BEARER_TOKEN_BEDROCK) cannot be combined with aws_profile: unset one of them."
)


class BedrockProvider:
    """Claude through Amazon Bedrock; the SDK client lives in ``async with``."""

    provider_name = BEDROCK_PROVIDER_NAME

    def __init__(self, settings: BedrockProviderSettings) -> None:
        self._settings = settings
        self._price_table = PriceTable(settings.model_prices)
        self._lifecycle: ClientLifecycle[BedrockClient] = ClientLifecycle(
            provider_name=BEDROCK_PROVIDER_NAME
        )

    # ---- Identity, prices and model ids ----

    @property
    def price_table(self) -> PriceTable:
        """The prices from ``settings.model_prices``."""
        return self._price_table

    def native_model_identifier(self, model: ModelIdentifier) -> str:
        """Return the override for ``model``, else ``model_identifier_prefix + model``."""
        override = self._settings.model_identifier_overrides.get(model)
        if override is not None:
            return override

        return self._settings.model_identifier_prefix + model

    # ---- Requests and errors ----

    def messages(self) -> AsyncMessages:
        """Return the open client's messages resource."""
        return self._lifecycle.current_client().messages

    def translate_provider_error(self, error: Exception) -> ModelError | None:
        """Translate botocore credential errors; return ``None`` for anything else."""
        return translate_bedrock_error(error)

    # ---- Lifecycle ----

    async def __aenter__(self) -> Self:
        await self._lifecycle.open(
            construct=self._construct_client,
            check_credentials=self._check_credentials,
        )

        return self

    async def __aexit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._lifecycle.close()

    async def _check_credentials(self, client: BedrockClient) -> None:
        """Run the preflight in a worker thread: botocore may block on files or endpoints."""
        await asyncio.to_thread(
            preflight_bedrock_credentials,
            bearer_key=client.api_key,
            aws_profile=self._settings.aws_profile,
            aws_region=self._settings.aws_region,
        )

    def _construct_client(self) -> BedrockClient:
        """Build the endpoint's SDK client; turn any failure into a value-free error."""
        settings = self._settings
        options = client_construction_options(settings.timeouts, base_url=settings.base_url)

        try:
            if settings.endpoint == "mantle":
                return AsyncAnthropicBedrockMantle(
                    aws_region=settings.aws_region,
                    aws_profile=settings.aws_profile,
                    **options,
                )

            return AsyncAnthropicBedrock(
                aws_region=settings.aws_region,
                aws_profile=settings.aws_profile,
                **options,
            )
        except Exception as error:
            failure_type_name = type(error).__name__

        # Raised outside the except block, so the SDK's text is neither shown nor chained.
        raise ConfigurationError(
            f"The Amazon Bedrock SDK client could not be constructed ({failure_type_name}).",
            hint=_CONSTRUCTION_HINT,
            details={
                "provider_name": BEDROCK_PROVIDER_NAME,
                "endpoint": settings.endpoint,
                "failure_type": failure_type_name,
            },
        )
