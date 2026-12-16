"""The construction options every SDK client gets: no client retries, explicit timeouts.

Contract
--------
Public names:
- ``ClientConstructionOptions``: a ``TypedDict`` (a plain ``dict`` at run time) with
  ``max_retries: int``, ``timeout: anthropic.Timeout`` and, only when set,
  ``base_url: str``. It is typed so that ``AsyncAnthropic(**options)`` and the two
  Bedrock clients type-check without casts (mypy rejects ``**dict[str, object]``).
- ``client_construction_options(timeouts, *, base_url) -> ClientConstructionOptions``:
  the result always contains ``max_retries=0`` and
  ``timeout=anthropic.Timeout(request_timeout_seconds, connect=connect_timeout_seconds)``,
  plus ``base_url`` when it is not ``None``.

Invariants:
- ``max_retries`` is always ``0``: ``models.ClaudeModelClient`` owns retries, so every
  attempt passes the run budget and emits its retry events. Both built-in providers
  construct their SDK clients only through this function.
- When ``base_url`` is ``None`` the key is left out, so the SDK resolves the endpoint
  itself (its base-URL environment variable, then its official endpoint; in tests, the
  tripwire base URL of the safety net).

This module does NOT construct SDK clients or resolve credentials.
"""

from typing import NotRequired, TypedDict

from anthropic import Timeout

from base_harness.providers.provider_settings import TimeoutSettings

# ClaudeModelClient owns retries; the SDK client must never retry on its own.
CLIENT_MAX_RETRIES = 0


class ClientConstructionOptions(TypedDict):
    """Keyword arguments shared by ``AsyncAnthropic`` and both Bedrock SDK clients."""

    max_retries: int
    timeout: Timeout
    base_url: NotRequired[str]


def client_construction_options(
    timeouts: TimeoutSettings, *, base_url: str | None
) -> ClientConstructionOptions:
    """Return the client options: no retries, the configured timeouts, maybe a base URL.

    Args:
        timeouts: The provider's timeout settings.
        base_url: The endpoint address, or ``None`` for the SDK's own endpoint resolution.

    Returns:
        ``max_retries=0`` and the timeout, plus ``base_url`` when it is not ``None``.
    """
    options = ClientConstructionOptions(
        max_retries=CLIENT_MAX_RETRIES,
        timeout=Timeout(
            timeouts.request_timeout_seconds,
            connect=timeouts.connect_timeout_seconds,
        ),
    )

    if base_url is not None:
        options["base_url"] = base_url

    return options
