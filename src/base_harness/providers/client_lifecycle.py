"""The SDK client lifecycle shared by the built-in providers: open once, one event loop, close.

Contract
--------
Internal to ``providers`` (not re-exported). Public names:
- ``ClosableClient``: the ``Protocol`` of what is managed, ``async close() -> None``
  (every ``anthropic`` SDK client has it).
- ``ClientLifecycle[ClientT](*, provider_name)``: the state of one provider's SDK client:
  unopened, then open (holding the client and the event loop that opened it), then
  closed for good.
  - ``require_unopened()``: raises ``ConfigurationError`` when the provider was already
    opened or closed (a provider is opened at most once). A failed open records nothing,
    so the caller may try again.
  - ``record_opened(client)``: stores the client and the running event loop. Call it
    from inside ``__aenter__`` once construction and credential checks have succeeded.
  - ``current_client() -> ClientT``: the open client; raises ``ConfigurationError``
    when not opened, closed, or called outside the event loop that opened it (also
    when no event loop is running).
  - ``async close()``: marks the lifecycle closed (terminal) and closes the client if
    one was open.

Every error is a ``ConfigurationError`` (not retryable) whose details carry
``provider_name``, and whose hint says how to use the provider correctly.

This module does NOT construct SDK clients or check credentials (the providers do).
"""

import asyncio
from dataclasses import dataclass
from typing import Protocol

from base_harness.errors import ConfigurationError

_SCOPE_HINT = (
    "Open the provider with `async with provider:` and use it only inside that block, in "
    "the same event loop; build a new provider (build_model_provider) for each block."
)


class ClosableClient(Protocol):
    """Anything with an async ``close()``: every ``anthropic`` SDK client."""

    async def close(self) -> None:
        """Release the client's connections."""
        ...


@dataclass(frozen=True, slots=True)
class _OpenedClient[ClientT]:
    """The open client and the event loop that opened it."""

    client: ClientT
    event_loop: asyncio.AbstractEventLoop


class ClientLifecycle[ClientT: ClosableClient]:
    """Tracks one provider's SDK client: unopened, open in one event loop, then closed."""

    def __init__(self, *, provider_name: str) -> None:
        self._provider_name = provider_name
        self._opened: _OpenedClient[ClientT] | None = None
        self._closed = False

    # ---- Opening ----

    def require_unopened(self) -> None:
        """Raise ``ConfigurationError`` unless the provider has never been opened."""
        if self._opened is None and not self._closed:
            return

        raise self._lifecycle_error("has already been opened; a provider is opened at most once")

    def record_opened(self, client: ClientT) -> None:
        """Store the open client and the running event loop."""
        self._opened = _OpenedClient(client=client, event_loop=asyncio.get_running_loop())

    # ---- Use ----

    def current_client(self) -> ClientT:
        """Return the open client, if called inside the event loop that opened it."""
        if self._closed:
            raise self._lifecycle_error("has been closed")

        opened = self._opened
        if opened is None:
            raise self._lifecycle_error("has not been opened")

        if _running_event_loop() is not opened.event_loop:
            raise self._lifecycle_error(
                "is used from another event loop than the one that opened it"
            )

        return opened.client

    # ---- Closing ----

    async def close(self) -> None:
        """Close the client, if open; the lifecycle is closed for good either way."""
        opened = self._opened
        self._opened = None
        self._closed = True

        if opened is not None:
            await opened.client.close()

    # ---- Errors ----

    def _lifecycle_error(self, problem: str) -> ConfigurationError:
        """Build the lifecycle error for ``problem``."""
        return ConfigurationError(
            f"The {self._provider_name} model provider {problem}.",
            hint=_SCOPE_HINT,
            details={"provider_name": self._provider_name},
        )


def _running_event_loop() -> asyncio.AbstractEventLoop | None:
    """The running event loop, or ``None`` when called outside any event loop."""
    try:
        return asyncio.get_running_loop()
    except RuntimeError:
        return None
