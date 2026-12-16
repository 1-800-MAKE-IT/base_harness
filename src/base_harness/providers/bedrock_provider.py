"""``BedrockProvider``: Claude through Amazon Bedrock, on the Mantle or the runtime endpoint.

Contract
--------
``class BedrockProvider(settings: BedrockProviderSettings)`` implements
``ModelProvider`` with ``provider_name = "bedrock"``:
- ``__aenter__`` builds ``AsyncAnthropicBedrockMantle`` (``endpoint: mantle``) or
  ``AsyncAnthropicBedrock`` (``endpoint: runtime``) through ``sdk_client_options``, in
  the running event loop, always passing ``aws_region`` and ``aws_profile`` (``None``
  is the SDK's own default, the default AWS credential chain).
  - A construction ``AnthropicError`` or ``ValueError`` becomes ``ConfigurationError``
    (for example a Bedrock API key together with ``aws_profile`` on runtime).
  - Then the **credential preflight**, which mirrors the SDK's own choice of
    authentication: both clients set ``client.api_key`` exactly when they will send a
    bearer key instead of signing with SigV4 (verified in the anthropic 2.20.0 source:
    Mantle reads ``AWS_BEARER_TOKEN_BEDROCK`` or ``ANTHROPIC_AWS_API_KEY`` unless
    ``aws_profile`` is set; runtime reads ``AWS_BEARER_TOKEN_BEDROCK``). With a bearer
    key the preflight is skipped. Otherwise ``require_aws_credentials`` runs in a
    worker thread with a fresh ``boto3.Session``; on failure the client is closed and
    ``ModelAuthenticationError`` propagates.
- ``__aexit__`` closes the client; the provider cannot be opened again.
- ``messages()`` returns the open client's ``AsyncMessages``; lifecycle misuse raises
  ``ConfigurationError`` (``client_lifecycle.py``).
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

from anthropic import AnthropicError, AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.resources.messages import AsyncMessages

from base_harness.errors import ConfigurationError, ModelError
from base_harness.providers.bedrock_credentials import (
    BEDROCK_PROVIDER_NAME,
    require_aws_credentials,
    translate_bedrock_error,
)
from base_harness.providers.client_lifecycle import ClientLifecycle
from base_harness.providers.model_pricing import PriceTable
from base_harness.providers.provider_settings import BedrockProviderSettings
from base_harness.providers.sdk_client_options import sdk_client_options
from base_harness.types import ModelIdentifier

type BedrockClient = AsyncAnthropicBedrockMantle | AsyncAnthropicBedrock

_CONSTRUCTION_HINT = (
    "Check aws_region, aws_profile, base_url and endpoint in the bedrock provider "
    "settings. On the runtime endpoint a Bedrock API key (AWS_BEARER_TOKEN_BEDROCK) "
    "cannot be combined with aws_profile: unset one of them."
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
        self._lifecycle.require_unopened()

        client = self._construct_client()

        try:
            # The client sets api_key exactly when it sends a bearer key, not SigV4.
            if client.api_key is None:
                await asyncio.to_thread(
                    require_aws_credentials,
                    aws_profile=self._settings.aws_profile,
                    aws_region=self._settings.aws_region,
                )
        except BaseException:
            await client.close()
            raise

        self._lifecycle.record_opened(client)

        return self

    async def __aexit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._lifecycle.close()

    def _construct_client(self) -> BedrockClient:
        """Build the endpoint's SDK client; translate the SDK's construction errors."""
        settings = self._settings
        options = sdk_client_options(settings.timeouts, base_url=settings.base_url)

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
        except (AnthropicError, ValueError) as error:
            raise ConfigurationError(
                f"The Amazon Bedrock SDK client rejected its configuration: {error}",
                hint=_CONSTRUCTION_HINT,
                details={"provider_name": BEDROCK_PROVIDER_NAME, "endpoint": settings.endpoint},
            ) from error
