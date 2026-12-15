"""Simulated HTTP error responses for the fake Claude server.

Contract
--------
- ``SimulatedHttpError``: frozen dataclass ``{status, error_type, message,
  retry_after_seconds=None}``. A policy returns one instead of a response dict to make
  the server answer with that status and the first-party error body
  ``{"type": "error", "error": {"type": error_type, "message": message}}``.
  - ``response_body()`` returns that body as a fresh dict.
  - ``response_headers()`` returns ``retry-after`` (whole seconds, rounded up) and
    ``retry-after-ms`` header pairs when ``retry_after_seconds`` is set, else ``()``.
    The SDK prefers ``retry-after-ms``, so sub-second waits keep tests fast.
- ``standard_http_error(status, *, message=None, retry_after_seconds=None)`` builds a
  ``SimulatedHttpError`` with the error ``type`` the Anthropic API uses for that status
  (for example 429 -> ``rate_limit_error``, 529 -> ``overloaded_error``).

Errors
------
- ``InvalidSimulationError`` when ``status`` is outside 400-599, ``error_type`` is
  empty, or ``retry_after_seconds`` is negative.

Invariants
----------
- Instances are immutable and hashable, so a script can reuse one error many times.

This module does not decide retry behaviour: the real SDK does, from status and headers.
"""

import math
from dataclasses import dataclass
from types import MappingProxyType

from base_harness.testing.testing_errors import InvalidSimulationError

STANDARD_ERROR_TYPES = MappingProxyType(
    {
        400: "invalid_request_error",
        401: "authentication_error",
        403: "permission_error",
        404: "not_found_error",
        413: "request_too_large",
        429: "rate_limit_error",
        500: "api_error",
        529: "overloaded_error",
    }
)

LOWEST_ERROR_STATUS = 400
HIGHEST_ERROR_STATUS = 599
LOWEST_SERVER_ERROR_STATUS = 500


# ---- Simulated error value ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SimulatedHttpError:
    """An error status the fake server returns instead of a message."""

    status: int
    error_type: str
    message: str
    retry_after_seconds: float | None = None

    def __post_init__(self) -> None:
        if not LOWEST_ERROR_STATUS <= self.status <= HIGHEST_ERROR_STATUS:
            raise InvalidSimulationError(
                f"SimulatedHttpError status must be between 400 and 599, got {self.status}."
            )

        if not self.error_type:
            raise InvalidSimulationError("SimulatedHttpError error_type must not be empty.")

        if self.retry_after_seconds is not None and self.retry_after_seconds < 0:
            raise InvalidSimulationError(
                "SimulatedHttpError retry_after_seconds must be zero or positive, "
                f"got {self.retry_after_seconds}."
            )

    def response_body(self) -> dict[str, object]:
        """The first-party error body sent with the status."""
        return {
            "type": "error",
            "error": {"type": self.error_type, "message": self.message},
        }

    def response_headers(self) -> tuple[tuple[str, str], ...]:
        """Extra response headers: the retry hints, when set."""
        if self.retry_after_seconds is None:
            return ()

        whole_seconds = math.ceil(self.retry_after_seconds)
        milliseconds = round(self.retry_after_seconds * 1000)

        return (
            ("retry-after", str(whole_seconds)),
            ("retry-after-ms", str(milliseconds)),
        )


# ---- Standard errors ---------------------------------------------------------------------


def standard_http_error(
    status: int,
    *,
    message: str | None = None,
    retry_after_seconds: float | None = None,
) -> SimulatedHttpError:
    """Build an error with the Anthropic API's error type for ``status``.

    Args:
        status: The HTTP status, 400-599.
        message: The error message; a generic one naming the status when omitted.
        retry_after_seconds: Optional retry hint sent as response headers.

    Returns:
        The simulated error.
    """
    error_type = STANDARD_ERROR_TYPES.get(status)

    if error_type is None and status >= LOWEST_SERVER_ERROR_STATUS:
        error_type = "api_error"

    if error_type is None:
        error_type = "invalid_request_error"

    return SimulatedHttpError(
        status=status,
        error_type=error_type,
        message=message if message is not None else f"Simulated HTTP {status} ({error_type}).",
        retry_after_seconds=retry_after_seconds,
    )
