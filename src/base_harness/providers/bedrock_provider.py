"""``BedrockProvider``: Claude through Amazon Bedrock, on the Mantle or the runtime endpoint.

Contract
--------
``class BedrockProvider(settings: BedrockProviderSettings)`` implements
``ModelProvider``:
- ``__init__`` picks the client class (``AsyncAnthropicBedrockMantle`` for
  ``endpoint: mantle``, ``AsyncAnthropicBedrock`` for ``endpoint: runtime``), then
  makes one constructor call with ``aws_region``, ``aws_profile``, ``base_url``,
  ``timeout=settings.timeouts.client_timeout()`` and ``max_retries``. ``aws_profile``
  and ``base_url`` are passed as is: ``None`` leaves the credential chain and the
  endpoint to the SDK's own resolution. A construction error of the SDK propagates raw.
- ``provider_name`` is ``"bedrock_mantle"`` or ``"bedrock_runtime"``.
- ``messages`` is the client's ``AsyncMessages``.
- ``native_model_identifier(model)``: the override for ``model`` when
  ``model_identifier_overrides`` has one, else ``model_identifier_prefix + model``.
- ``translate_provider_error`` delegates to ``bedrock_errors.translate_bedrock_error``
  with ``provider_name``: botocore credential errors and the SDK's missing-credentials
  ``RuntimeError`` become ``ModelAuthenticationError``; anything else returns ``None``.
- ``price_table`` is built from ``settings.model_prices``.
- ``__aenter__`` returns the provider; ``__aexit__`` awaits ``client.close()``.

This module does NOT retry (the SDK does), build requests or translate SDK exceptions
(``models`` does).
"""

from typing import Self

from anthropic import AsyncAnthropicBedrock, AsyncAnthropicBedrockMantle
from anthropic.resources.messages import AsyncMessages

from base_harness.errors import ModelError
from base_harness.providers.bedrock_errors import translate_bedrock_error
from base_harness.providers.model_pricing import PriceTable
from base_harness.providers.provider_settings import BedrockProviderSettings
from base_harness.types import ModelIdentifier


class BedrockProvider:
    """Claude through Amazon Bedrock; the endpoint's SDK client is built here."""

    def __init__(self, settings: BedrockProviderSettings) -> None:
        self._settings = settings
        self._price_table = PriceTable(settings.model_prices)

        client_class = (
            AsyncAnthropicBedrockMantle if settings.endpoint == "mantle" else AsyncAnthropicBedrock
        )
        self._client = client_class(
            aws_region=settings.aws_region,
            aws_profile=settings.aws_profile,
            base_url=settings.base_url,
            timeout=settings.timeouts.client_timeout(),
            max_retries=settings.max_retries,
        )

    # ---- Identity, prices and model ids ----

    @property
    def provider_name(self) -> str:
        """``"bedrock_mantle"`` or ``"bedrock_runtime"``, from the settings' endpoint."""
        return f"bedrock_{self._settings.endpoint}"

    @property
    def price_table(self) -> PriceTable:
        """The prices from ``settings.model_prices``."""
        return self._price_table

    def native_model_identifier(self, model: ModelIdentifier) -> str:
        """Return the override for ``model``, else ``model_identifier_prefix + model``."""
        return self._settings.model_identifier_overrides.get(
            model, self._settings.model_identifier_prefix + model
        )

    # ---- Requests and errors ----

    @property
    def messages(self) -> AsyncMessages:
        """The client's messages resource."""
        return self._client.messages

    def translate_provider_error(self, error: Exception) -> ModelError | None:
        """Translate botocore credential errors; return ``None`` for anything else."""
        return translate_bedrock_error(error, provider_name=self.provider_name)

    # ---- Context manager ----

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exception_details: object) -> None:
        await self._client.close()
