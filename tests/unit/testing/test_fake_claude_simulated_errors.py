"""Unit tests for ``base_harness.testing.simulated_errors``.

Contract under test
-------------------
- ``SimulatedHttpError.response_body()`` is the first-party error body
  ``{"type": "error", "error": {"type", "message"}}``.
- ``response_headers()`` is empty without a retry hint, else ``retry-after`` (whole
  seconds, rounded up) and ``retry-after-ms``.
- Construction rejects statuses outside 400-599, empty error types and negative retry
  hints with ``InvalidSimulationError``.
- ``standard_http_error`` picks the Anthropic error type for a status.

These tests are pure: no server, no SDK.
"""

import pytest

from base_harness.testing.simulated_errors import SimulatedHttpError, standard_http_error
from base_harness.testing.testing_errors import InvalidSimulationError


def test_response_body_is_the_first_party_error_shape() -> None:
    error = SimulatedHttpError(status=429, error_type="rate_limit_error", message="Slow down.")

    assert error.response_body() == {
        "type": "error",
        "error": {"type": "rate_limit_error", "message": "Slow down."},
    }
    assert error.response_headers() == ()


def test_retry_hint_becomes_both_retry_headers() -> None:
    error = SimulatedHttpError(
        status=529, error_type="overloaded_error", message="Busy.", retry_after_seconds=0.25
    )

    assert error.response_headers() == (("retry-after", "1"), ("retry-after-ms", "250"))


@pytest.mark.parametrize(
    ("status", "error_type", "retry_after_seconds"),
    [
        (200, "api_error", None),
        (600, "api_error", None),
        (500, "", None),
        (429, "rate_limit_error", -1.0),
    ],
)
def test_invalid_errors_are_rejected(
    status: int, error_type: str, retry_after_seconds: float | None
) -> None:
    with pytest.raises(InvalidSimulationError):
        SimulatedHttpError(
            status=status,
            error_type=error_type,
            message="Invalid.",
            retry_after_seconds=retry_after_seconds,
        )


@pytest.mark.parametrize(
    ("status", "expected_error_type"),
    [
        (400, "invalid_request_error"),
        (401, "authentication_error"),
        (403, "permission_error"),
        (404, "not_found_error"),
        (409, "invalid_request_error"),
        (413, "request_too_large"),
        (429, "rate_limit_error"),
        (500, "api_error"),
        (503, "api_error"),
        (529, "overloaded_error"),
    ],
)
def test_standard_http_error_uses_the_api_error_type(status: int, expected_error_type: str) -> None:
    error = standard_http_error(status)

    assert error.status == status
    assert error.error_type == expected_error_type
    assert str(status) in error.message


def test_standard_http_error_keeps_a_custom_message_and_retry_hint() -> None:
    error = standard_http_error(429, message="Throttled.", retry_after_seconds=0.5)

    assert error.message == "Throttled."
    assert error.retry_after_seconds == 0.5
