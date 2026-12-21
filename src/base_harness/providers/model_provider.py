"""``ModelProvider``: the injection point that says where Claude is served and how to reach it.

Contract
--------
``class ModelProvider(Protocol)``. The providers differ in exactly four places, and each
is a member here: the SDK client (``messages``), the wire model id
(``native_model_identifier``), provider-specific exceptions
(``translate_provider_error``) and prices (``price_table``). Members:
- ``provider_name: str`` (read-only): ``"anthropic"``, ``"bedrock_mantle"`` or
  ``"bedrock_runtime"``, for events, traces and error details.
- ``price_table: PriceTable`` (read-only): built from the settings' ``model_prices``.
- ``native_model_identifier(model) -> str``: the wire model id for a neutral id. Pure.
- ``messages: AsyncMessages`` (read-only): the SDK client's messages resource.
- ``translate_provider_error(error: Exception) -> ModelError | None``.
- ``async __aenter__() -> Self``: returns the provider; does nothing else.
- ``async __aexit__(*exception_details) -> None``: closes the SDK client.

The contract every implementation keeps:
- The SDK client is built in the provider's constructor, with the settings' timeouts
  and ``max_retries``: the SDK does the retries.
- ``translate_provider_error`` handles only non-SDK exceptions raised by the provider's
  own machinery (for example the Bedrock missing-credentials ``RuntimeError``); ``None``
  means "not mine". It takes ``Exception``, never ``BaseException``, so cancellation is
  never translated.
- Credentials come only from the SDK and AWS credential chains.

This module defines no implementation: see ``anthropic_provider.py`` and
``bedrock_provider.py``.
"""

from typing import Protocol, Self

from anthropic.resources.messages import AsyncMessages

from base_harness.errors import ModelError
from base_harness.providers.model_pricing import PriceTable
from base_harness.types import ModelIdentifier


class ModelProvider(Protocol):
    """Where Claude is served: the SDK resource, wire model ids, errors and prices."""

    # ---- Identity and prices ----

    @property
    def provider_name(self) -> str:
        """``"anthropic"``, ``"bedrock_mantle"`` or ``"bedrock_runtime"``."""
        ...

    @property
    def price_table(self) -> PriceTable:
        """The provider's prices, built from its settings' ``model_prices``."""
        ...

    # ---- Requests ----

    def native_model_identifier(self, model: ModelIdentifier) -> str:
        """Return the wire model id for a neutral model id (pure)."""
        ...

    @property
    def messages(self) -> AsyncMessages:
        """The SDK client's messages resource."""
        ...

    def translate_provider_error(self, error: Exception) -> ModelError | None:
        """Translate a non-SDK exception of the provider's own machinery, or return ``None``."""
        ...

    # ---- Context manager ----

    async def __aenter__(self) -> Self:
        """Return the provider; do nothing else."""
        ...

    async def __aexit__(self, *exception_details: object) -> None:
        """Close the SDK client."""
        ...
