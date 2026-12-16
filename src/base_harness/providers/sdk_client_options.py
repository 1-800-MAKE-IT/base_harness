"""The construction options every SDK client gets: no SDK retries, explicit timeouts.

Contract
--------
Public names:
- ``SdkClientOptions``: a ``TypedDict`` (a plain ``dict`` at run time) with
  ``max_retries: int``, ``timeout: anthropic.Timeout`` and, only when set,
  ``base_url: str``. It is typed so that ``AsyncAnthropic(**options)`` and the two
  Bedrock clients type-check without casts.
- ``sdk_client_options(timeouts, *, base_url) -> SdkClientOptions``: the result always
  contains ``max_retries=0`` and
  ``timeout=anthropic.Timeout(request_timeout_seconds, connect=connect_timeout_seconds)``,
  plus ``base_url`` when it is not ``None``.

Invariants:
- ``max_retries`` is always ``0``: ``models.ClaudeModelClient`` owns retries, so every
  attempt passes the run budget and emits its retry events. Both built-in providers
  construct their SDK clients only through this function.
- When ``base_url`` is ``None`` the key is left out, so the SDK resolves its official
  endpoint (or, in tests, the tripwire base URL of the safety net).

This module does NOT construct SDK clients or resolve credentials.
"""

from typing import NotRequired, TypedDict

from anthropic import Timeout

from base_harness.providers.provider_settings import TimeoutSettings

# ClaudeModelClient owns retries; the SDK must never retry on its own.
SDK_MAX_RETRIES = 0


class SdkClientOptions(TypedDict):
    """Keyword arguments shared by ``AsyncAnthropic`` and both Bedrock SDK clients."""

    max_retries: int
    timeout: Timeout
    base_url: NotRequired[str]


def sdk_client_options(timeouts: TimeoutSettings, *, base_url: str | None) -> SdkClientOptions:
    """Return the SDK client options: no retries, the configured timeouts, maybe a base URL.

    Args:
        timeouts: The provider's timeout settings.
        base_url: The endpoint URL, or ``None`` for the SDK's official endpoint.

    Returns:
        ``max_retries=0`` and the timeout, plus ``base_url`` when it is not ``None``.
    """
    options = SdkClientOptions(
        max_retries=SDK_MAX_RETRIES,
        timeout=Timeout(
            timeouts.request_timeout_seconds,
            connect=timeouts.connect_timeout_seconds,
        ),
    )

    if base_url is not None:
        options["base_url"] = base_url

    return options
