"""The SDK client lifecycle shared by the built-in providers: open once, one event loop, close.

Contract
--------
Internal to ``providers`` (not re-exported). Public names:
- ``ClosableClient``: the ``Protocol`` of what is managed, ``async close() -> None``
  (every ``anthropic`` SDK client has it).
- ``ClientLifecycle[ClientT](*, provider_name)``: the state of one provider's SDK client:
  unopened, opening, open (holding the client and the event loop that opened it), then
  closed for good.
  - ``async open(*, construct, check_credentials)``: marks the lifecycle *opening*
    synchronously, before its first await, so a concurrent second open raises. Then it
    calls ``construct()`` and awaits ``check_credentials(client)``. On success the client
    and the running event loop are recorded. On any failure it closes the client it
    built (if any), returns to *unopened* (so the caller may open again) and re-raises.
  - ``current_client() -> ClientT``: the open client; raises ``ConfigurationError``
    when not opened, closed, or called outside the event loop that opened it (also
    when no event loop is running).
  - ``async close()``: marks the lifecycle closed (terminal) and closes the client if
    one was open.

Every lifecycle error is a ``ConfigurationError`` (not retryable) whose details carry
``provider_name`` and whose hint says how to use the provider correctly. A second open,
while opening, open or closed, raises one ("opened at most once").

This module does NOT construct SDK clients or check credentials: the providers pass
those steps in.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import StrEnum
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


class _LifecycleState(StrEnum):
    """Where one provider's SDK client is in its life."""

    UNOPENED = "unopened"
    OPENING = "opening"
    OPEN = "open"
    CLOSED = "closed"


@dataclass(frozen=True, slots=True)
class _OpenedClient[ClientT]:
    """The open client and the event loop that opened it."""

    client: ClientT
    event_loop: asyncio.AbstractEventLoop


class ClientLifecycle[ClientT: ClosableClient]:
    """Tracks one provider's SDK client: unopened, opening, open in one loop, then closed."""

    def __init__(self, *, provider_name: str) -> None:
        self._provider_name = provider_name
        self._state = _LifecycleState.UNOPENED
        self._opened: _OpenedClient[ClientT] | None = None

    # ---- Opening ----

    async def open(
        self,
        *,
        construct: Callable[[], ClientT],
        check_credentials: Callable[[ClientT], Awaitable[None]],
    ) -> None:
        """Construct and check the client; record it, or clean up and stay unopened."""
        if self._state is not _LifecycleState.UNOPENED:
            raise self._lifecycle_error(
                "has already been opened; a provider is opened at most once"
            )

        # Set before the first await, so a concurrent second open sees it.
        self._state = _LifecycleState.OPENING

        try:
            client = construct()
        except BaseException:
            self._abandon_opening()
            raise

        try:
            await check_credentials(client)
        except BaseException:
            self._abandon_opening()
            await client.close()
            raise

        if self._state is not _LifecycleState.OPENING:
            # close() ran while the credentials were being checked.
            await client.close()
            raise self._lifecycle_error("has been closed")

        self._opened = _OpenedClient(client=client, event_loop=asyncio.get_running_loop())
        self._state = _LifecycleState.OPEN

    def _abandon_opening(self) -> None:
        """Return to unopened after a failed open (unless closed meanwhile)."""
        if self._state is _LifecycleState.OPENING:
            self._state = _LifecycleState.UNOPENED

    # ---- Use ----

    def current_client(self) -> ClientT:
        """Return the open client, if called inside the event loop that opened it."""
        if self._state is _LifecycleState.CLOSED:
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
        self._state = _LifecycleState.CLOSED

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
