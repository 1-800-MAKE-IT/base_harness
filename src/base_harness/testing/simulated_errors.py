"""Scripted HTTP errors: what a policy returns to make the server refuse a request.

Contract
--------
- ``SimulatedError``: frozen dataclass ``{status, error_type, message, headers}``. The
  server answers it with ``status``, ``headers`` and ``error_body(error)``.
- Builders, each returning a fresh ``SimulatedError``:

  | Builder | ``status``, ``error_type`` |
  |---|---|
  | ``rate_limited()`` | 429, ``rate_limit_error``, with header ``retry-after-ms: 1`` |
  | ``overloaded()`` | 529, ``overloaded_error`` |
  | ``authentication_failed()`` | 401, ``authentication_error`` |
  | ``invalid_request(message)`` | 400, ``invalid_request_error`` |
  | ``not_found()`` | 404, ``not_found_error`` |

- ``error_body(error) -> dict``: the first-party error body
  ``{"type": "error", "error": {"type": error_type, "message": message}}``.

Invariants
----------
- The SDK maps each status to its own exception class (``RateLimitError``,
  ``OverloadedError``, ``AuthenticationError``, ``BadRequestError``, ``NotFoundError``)
  and decides any retry itself, from the status and headers.

This module does no I/O.
"""

from collections.abc import Mapping
from dataclasses import dataclass

# ---- The error value --------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SimulatedError:
    """An HTTP error the fake server answers instead of a message."""

    status: int
    error_type: str
    message: str
    headers: Mapping[str, str]


# ---- Builders ---------------------------------------------------------------------------


def rate_limited() -> SimulatedError:
    """HTTP 429, with ``retry-after-ms: 1``: the SDK honours it, so a retry is fast.

    The SDK ignores ``retry-after: 0`` and would back off 0.5 s, then 1 s.
    """
    return SimulatedError(429, "rate_limit_error", "Simulated rate limit.", {"retry-after-ms": "1"})


def overloaded() -> SimulatedError:
    """HTTP 529: the service is overloaded."""
    return SimulatedError(529, "overloaded_error", "Simulated overload.", {})


def authentication_failed() -> SimulatedError:
    """HTTP 401: the credentials were refused."""
    return SimulatedError(401, "authentication_error", "Simulated authentication failure.", {})


def invalid_request(message: str) -> SimulatedError:
    """HTTP 400 with ``message``."""
    return SimulatedError(400, "invalid_request_error", message, {})


def not_found() -> SimulatedError:
    """HTTP 404: no such model or resource."""
    return SimulatedError(404, "not_found_error", "Simulated not found.", {})


# ---- The body ---------------------------------------------------------------------------


def error_body(error: SimulatedError) -> dict[str, object]:
    """The first-party error body sent with ``error.status``."""
    return {"type": "error", "error": {"type": error.error_type, "message": error.message}}
