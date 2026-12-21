"""``AnthropicProvider``: Claude through the Anthropic API, with the ``AsyncAnthropic`` client.

Contract
--------
``class AnthropicProvider(settings: AnthropicProviderSettings)`` implements
``ModelProvider`` with ``provider_name = "anthropic"``:
- ``__init__`` builds the client:
  ``AsyncAnthropic(base_url=settings.base_url, timeout=settings.timeouts.client_timeout(),
  max_retries=settings.max_retries)``. A ``base_url`` of ``None`` is passed as is, so
  the SDK resolves its own endpoint. The SDK resolves credentials (an API key, an auth
  token, a profile or federation); this code never reads or handles a key. A
  construction error of the SDK propagates raw.
- ``messages`` is the client's ``AsyncMessages``.
- ``native_model_identifier`` is the identity: the Anthropic API takes neutral ids.
- ``translate_provider_error`` always returns ``None``. A request raises SDK
  exceptions, which ``models`` translates, with one exception: missing credentials
  (no API key, auth token, profile or federation) surface as the SDK's raw
  ``TypeError``, raised before anything is sent.
- ``price_table`` is built from ``settings.model_prices``.
- ``__aenter__`` returns the provider; ``__aexit__`` awaits ``client.close()``.

This module does NOT retry (the SDK does), build requests or translate SDK exceptions
(``models`` does).
"""

from typing import Self

from anthropic import AsyncAnthropic
from anthropic.resources.messages import AsyncMessages

from base_harness.errors import ModelError
from base_harness.providers.model_pricing import PriceTable
from base_harness.providers.provider_settings import AnthropicProviderSettings
from base_harness.types import ModelIdentifier


class AnthropicProvider:
    """Claude through the Anthropic API; the ``AsyncAnthropic`` client is built here."""

    provider_name = "anthropic"

    def __init__(self, settings: AnthropicProviderSettings) -> None:
        self._price_table = PriceTable(settings.model_prices)
        self._client = AsyncAnthropic(
            base_url=settings.base_url,
            timeout=settings.timeouts.client_timeout(),
            max_retries=settings.max_retries,
        )

    # ---- Prices and model ids ----

    @property
    def price_table(self) -> PriceTable:
        """The prices from ``settings.model_prices``."""
        return self._price_table

    def native_model_identifier(self, model: ModelIdentifier) -> str:
        """Return ``model`` unchanged: the Anthropic API takes neutral model ids."""
        return model

    # ---- Requests and errors ----

    @property
    def messages(self) -> AsyncMessages:
        """The client's messages resource."""
        return self._client.messages

    def translate_provider_error(self, error: Exception) -> ModelError | None:
        """Return ``None``: this provider raises only SDK exceptions, which ``models`` owns."""
        del error

        return None

    # ---- Context manager ----

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exception_details: object) -> None:
        await self._client.close()
