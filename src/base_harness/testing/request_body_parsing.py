"""Parse a raw request body into a JSON object, refusing what the real API refuses.

Contract
--------
- ``BodyRejection``: frozen dataclass ``{status, error_type, message}`` describing why
  a body was refused.
- ``parse_request_body(raw_body, *, unread_length=None) -> Mapping[str, object] |
  BodyRejection``. ``unread_length`` is the declared length of a body the transport did
  not read because it is too large (``raw_body`` is then empty):
  - more than ``MAXIMUM_BODY_BYTES`` (32,000,000 bytes, read or declared; the real limit
    is "32 MB", so the fake takes the stricter decimal reading) -> 413
    ``request_too_large``;
  - not valid UTF-8 (including UTF-16 bodies that ``json.loads(bytes)`` would
    silently accept) -> 400 ``invalid_request_error``;
  - not valid JSON, including ``NaN``/``Infinity``/``-Infinity`` (which Python's
    ``json`` accepts but JSON does not) -> 400;
  - nested deeper than ``MAXIMUM_NESTING_DEPTH`` (64) arrays/objects, a limit of the
    fake that keeps every later step far from Python's recursion limit -> 400;
  - not a JSON object at the top level -> 400.

Invariants
----------
- Never raises for any input: every refusal is a ``BodyRejection``, never an HTTP 500.
- The depth check is iterative, so it cannot hit the recursion limit itself.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import NoReturn

MAXIMUM_BODY_BYTES = 32_000_000
MAXIMUM_NESTING_DEPTH = 64


@dataclass(frozen=True, slots=True)
class BodyRejection:
    """Why a request body was refused, as an HTTP error."""

    status: int
    error_type: str
    message: str


def parse_request_body(
    raw_body: bytes, *, unread_length: int | None = None
) -> Mapping[str, object] | BodyRejection:
    """Return the body as a JSON object, or the rejection the real API would give."""
    body_length = len(raw_body) if unread_length is None else unread_length

    if body_length > MAXIMUM_BODY_BYTES:
        return BodyRejection(
            status=413,
            error_type="request_too_large",
            message=(
                f"The request body is {body_length} bytes; the maximum is "
                f"{MAXIMUM_BODY_BYTES} bytes."
            ),
        )

    try:
        body_text = raw_body.decode("utf-8")
    except UnicodeDecodeError:
        return _invalid_body("The request body is not valid UTF-8.")

    try:
        parsed = json.loads(body_text, parse_constant=_reject_constant)
    except (ValueError, RecursionError) as error:
        return _invalid_body(f"The request body is not valid JSON: {error}")

    if _exceeds_nesting_depth(parsed):
        return _invalid_body(
            f"The request body is nested more than {MAXIMUM_NESTING_DEPTH} levels deep."
        )

    if not isinstance(parsed, dict):
        return _invalid_body("The request body must be a JSON object.")

    return parsed


# ---- Helpers ---------------------------------------------------------------------------


def _reject_constant(name: str) -> NoReturn:
    """Refuse ``NaN`` and ``Infinity``, which are not JSON."""
    raise ValueError(f"{name} is not a valid JSON value")


def _exceeds_nesting_depth(value: object) -> bool:
    """Whether arrays/objects nest deeper than the limit (checked iteratively)."""
    pending: list[tuple[object, int]] = [(value, 1)]

    while pending:
        current, depth = pending.pop()

        if isinstance(current, dict):
            children: list[object] = list(current.values())
        elif isinstance(current, list):
            children = current
        else:
            continue

        if depth > MAXIMUM_NESTING_DEPTH:
            return True

        pending.extend((child, depth + 1) for child in children)

    return False


def _invalid_body(message: str) -> BodyRejection:
    """A 400 ``invalid_request_error`` rejection."""
    return BodyRejection(status=400, error_type="invalid_request_error", message=message)
