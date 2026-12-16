"""``ModelProvider``: the injection point that says where Claude is served and how to reach it.

Contract
--------
``class ModelProvider(Protocol)``. The providers differ in exactly four places, and each
is a member here: client construction and credentials (``__aenter__``), the wire model
id (``native_model_identifier``), provider-specific exceptions
(``translate_provider_error``) and prices (``price_table``). Members:
- ``provider_name: str`` (read-only): a short lowercase name for events, traces and
  error details (``anthropic``, ``bedrock``).
- ``price_table: PriceTable`` (read-only): built from the settings' ``model_prices``.
- ``native_model_identifier(model) -> str``: the wire model id for a neutral id. Pure.
- ``messages() -> AsyncMessages``: the SDK resource for the current request.
- ``translate_provider_error(error: Exception) -> ModelError | None``.
- ``async __aenter__() -> Self`` and ``async __aexit__(...) -> None``.

The contract every implementation keeps:
- Lifecycle: the SDK client exists only inside the provider's ``async with`` scope. It
  is created in ``__aenter__``, in the running event loop (which the provider records),
  and closed in ``__aexit__``. A provider is opened at most once; closed is terminal.
- ``messages()`` is synchronous (no first-call race) and raises ``ConfigurationError``
  when the provider has not been opened, has been closed, or is called from another
  event loop than the one that opened it.
- No SDK retries: the SDK client is built with ``max_retries=0``.
- ``translate_provider_error`` handles only non-SDK exceptions raised by the provider's
  own machinery (for example botocore credential errors); ``None`` means "not mine".
  It takes ``Exception``, never ``BaseException``, so cancellation is never translated.
- Credential problems are detected by the provider and raised with a
  provider-specific hint; server-side 401, 403 and 404 responses are translated by
  ``models`` with neutral hints.

This module defines no implementation: see ``anthropic_provider.py`` and
``bedrock_provider.py``.
"""

from types import TracebackType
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
        """A short lowercase name used in events, traces and error details."""
        ...

    @property
    def price_table(self) -> PriceTable:
        """The provider's prices, built from its settings' ``model_prices``."""
        ...

    # ---- Requests ----

    def native_model_identifier(self, model: ModelIdentifier) -> str:
        """Return the wire model id for a neutral model id (pure)."""
        ...

    def messages(self) -> AsyncMessages:
        """Return the SDK messages resource of the open client.

        Raises:
            ConfigurationError: The provider is not open, is closed, or is used from
                another event loop than the one that opened it.
        """
        ...

    def translate_provider_error(self, error: Exception) -> ModelError | None:
        """Translate a non-SDK exception of the provider's own machinery, or return ``None``."""
        ...

    # ---- Lifecycle ----

    async def __aenter__(self) -> Self:
        """Create the SDK client in the running event loop and check credentials."""
        ...

    async def __aexit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the SDK client; the provider cannot be opened again."""
        ...
