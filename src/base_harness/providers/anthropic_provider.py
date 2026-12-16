"""``AnthropicProvider``: Claude through the Anthropic API, with the ``AsyncAnthropic`` client.

Contract
--------
``class AnthropicProvider(settings: AnthropicProviderSettings)`` implements
``ModelProvider`` with ``provider_name = "anthropic"``:
- ``__aenter__`` builds
  ``AsyncAnthropic(**sdk_client_options(settings.timeouts, base_url=settings.base_url))``
  in the running event loop. The SDK resolves credentials at construction (an API key,
  an auth token, a profile or federation); this code never reads or handles a key.
  - A construction ``CredentialsError`` (for example a bad ``ANTHROPIC_PROFILE``)
    becomes ``ModelAuthenticationError``; a construction ``ValueError`` becomes
    ``ConfigurationError``.
  - Right after construction it checks credentials: when ``client.api_key``,
    ``client.auth_token`` and ``client.credentials`` are all ``None``, it closes the
    client and raises ``ModelAuthenticationError`` (hint: set ``ANTHROPIC_API_KEY`` or
    run ``ant auth login``). Without this check the SDK would raise a raw ``TypeError``
    at the first request.
- ``__aexit__`` closes the client; the provider cannot be opened again.
- ``messages()`` returns the open client's ``AsyncMessages``; lifecycle misuse raises
  ``ConfigurationError`` (``client_lifecycle.py``).
- ``native_model_identifier`` is the identity: the Anthropic API takes neutral ids.
- ``translate_provider_error`` always returns ``None``: every exception this client
  raises is an SDK exception, which ``models`` translates.
- ``price_table`` is built from ``settings.model_prices``.

Errors carry ``provider_name`` in their details and never contain a credential.

This module does NOT retry, build requests or translate SDK exceptions (``models``
does).
"""

from types import TracebackType
from typing import Self

from anthropic import AsyncAnthropic, CredentialsError
from anthropic.resources.messages import AsyncMessages

from base_harness.errors import ConfigurationError, ModelAuthenticationError, ModelError
from base_harness.providers.client_lifecycle import ClientLifecycle
from base_harness.providers.model_pricing import PriceTable
from base_harness.providers.provider_settings import AnthropicProviderSettings
from base_harness.providers.sdk_client_options import sdk_client_options
from base_harness.types import ModelIdentifier

ANTHROPIC_PROVIDER_NAME = "anthropic"
ANTHROPIC_CREDENTIALS_HINT = (
    "Set ANTHROPIC_API_KEY in the environment, or run `ant auth login` to create an "
    "Anthropic profile; never put credentials in configuration files."
)


class AnthropicProvider:
    """Claude through the Anthropic API; the ``AsyncAnthropic`` client lives in ``async with``."""

    provider_name = ANTHROPIC_PROVIDER_NAME

    def __init__(self, settings: AnthropicProviderSettings) -> None:
        self._settings = settings
        self._price_table = PriceTable(settings.model_prices)
        self._lifecycle: ClientLifecycle[AsyncAnthropic] = ClientLifecycle(
            provider_name=ANTHROPIC_PROVIDER_NAME
        )

    # ---- Identity, prices and model ids ----

    @property
    def price_table(self) -> PriceTable:
        """The prices from ``settings.model_prices``."""
        return self._price_table

    def native_model_identifier(self, model: ModelIdentifier) -> str:
        """Return ``model`` unchanged: the Anthropic API takes neutral model ids."""
        return model

    # ---- Requests and errors ----

    def messages(self) -> AsyncMessages:
        """Return the open client's messages resource."""
        return self._lifecycle.current_client().messages

    def translate_provider_error(self, error: Exception) -> ModelError | None:
        """Return ``None``: this provider raises only SDK exceptions, which ``models`` owns."""
        del error

        return None

    # ---- Lifecycle ----

    async def __aenter__(self) -> Self:
        self._lifecycle.require_unopened()

        client = self._construct_client()

        if client.api_key is None and client.auth_token is None and client.credentials is None:
            await client.close()
            raise ModelAuthenticationError(
                "No Anthropic API credentials were found: no API key, auth token, profile "
                "or federation is configured.",
                hint=ANTHROPIC_CREDENTIALS_HINT,
                details={"provider_name": ANTHROPIC_PROVIDER_NAME},
            )

        self._lifecycle.record_opened(client)

        return self

    async def __aexit__(
        self,
        exception_type: type[BaseException] | None,
        exception: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self._lifecycle.close()

    def _construct_client(self) -> AsyncAnthropic:
        """Build the SDK client; translate the SDK's construction errors."""
        options = sdk_client_options(self._settings.timeouts, base_url=self._settings.base_url)

        try:
            return AsyncAnthropic(**options)
        except CredentialsError as error:
            raise ModelAuthenticationError(
                f"The Anthropic SDK could not load the configured credentials: {error}",
                hint=ANTHROPIC_CREDENTIALS_HINT,
                details={"provider_name": ANTHROPIC_PROVIDER_NAME},
            ) from error
        except ValueError as error:
            raise ConfigurationError(
                f"The Anthropic SDK client rejected its configuration: {error}",
                hint="Check base_url and timeouts in the anthropic provider settings.",
                details={"provider_name": ANTHROPIC_PROVIDER_NAME},
            ) from error
