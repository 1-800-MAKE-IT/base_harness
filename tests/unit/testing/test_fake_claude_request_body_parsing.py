"""Unit tests for ``request_body_parsing`` and how the exchange answers refused bodies.

Contract under test
-------------------
- ``parse_request_body`` returns the JSON object of a valid UTF-8 body.
- It refuses, with a ``BodyRejection`` and never an exception: bodies over 32,000,000
  bytes (413 ``request_too_large``), non-UTF-8 bodies (including UTF-16, which
  ``json.loads(bytes)`` would accept), invalid JSON, ``NaN``/``Infinity``, nesting
  deeper than 64 levels (also far deeper than Python's recursion limit) and non-object
  JSON (all 400 ``invalid_request_error``).
- A declared length over the limit that the transport left unread
  (``unread_length`` / ``IncomingHttpRequest.unread_body_length``) also gets 413.
- The exchange answers a refused body with that status, ``x-should-retry: false`` and
  a ``"protocol_violation"`` journal flag, without recording the request: never 500.

These tests are pure: no sockets, no SDK.
"""

import json

import pytest

from base_harness.testing.http_exchange import FakeClaudeExchange, IncomingHttpRequest
from base_harness.testing.request_body_parsing import (
    MAXIMUM_BODY_BYTES,
    BodyRejection,
    parse_request_body,
)
from base_harness.testing.request_journal import RequestJournal
from base_harness.testing.simulated_policies import ScriptedPolicy


def nested_body(depth: int) -> bytes:
    return ('{"messages":' + "[" * depth + "]" * depth + "}").encode("utf-8")


def test_a_valid_body_is_parsed() -> None:
    assert parse_request_body(b'{"model": "m", "max_tokens": 5}') == {"model": "m", "max_tokens": 5}
    assert parse_request_body(nested_body(63)) == json.loads(nested_body(63))


@pytest.mark.parametrize(
    ("raw_body", "expected_fragment"),
    [
        ('{"text": "é"}'.encode("utf-16"), "not valid UTF-8"),
        (b'{"text": "\xff"}', "not valid UTF-8"),
        (b"{not json", "not valid JSON"),
        (b'{"temperature": NaN}', "NaN is not a valid JSON value"),
        (b'{"budget": -Infinity}', "-Infinity is not a valid JSON value"),
        (nested_body(64), "nested more than 64 levels"),
        (nested_body(100_000), "not valid JSON"),
        (b"[1, 2, 3]", "must be a JSON object"),
        (b"", "not valid JSON"),
    ],
    ids=["utf-16", "latin-1", "syntax", "nan", "infinity", "depth", "recursion", "array", "empty"],
)
def test_malformed_bodies_get_400(raw_body: bytes, expected_fragment: str) -> None:
    rejection = parse_request_body(raw_body)

    assert isinstance(rejection, BodyRejection)
    assert (rejection.status, rejection.error_type) == (400, "invalid_request_error")
    assert expected_fragment in rejection.message


def test_bodies_over_the_size_limit_get_413() -> None:
    padding = b" " * (MAXIMUM_BODY_BYTES - 1)

    rejection = parse_request_body(b"{}" + padding)

    assert rejection == BodyRejection(
        status=413,
        error_type="request_too_large",
        message="The request body is 32000001 bytes; the maximum is 32000000 bytes.",
    )
    unread = parse_request_body(b"", unread_length=40_000_000)
    assert isinstance(unread, BodyRejection)
    assert (unread.status, unread.error_type) == (413, "request_too_large")


def refused_reply_and_journal(
    body: bytes, unread_body_length: int | None = None
) -> tuple[int, tuple[tuple[str, str], ...], RequestJournal]:
    journal = RequestJournal()
    exchange = FakeClaudeExchange(
        ScriptedPolicy([]),
        journal,
        require_signed_requests=True,
        validate_protocol=True,
        region="us-east-1",
    )
    request = IncomingHttpRequest(
        method="POST",
        target="/anthropic/v1/messages",
        headers=(("Authorization", "Bearer fake-token"),),
        body=body,
        unread_body_length=unread_body_length,
    )
    reply = exchange.handle(request)

    return reply.status, reply.headers, journal


def test_the_exchange_flags_refused_bodies_without_recording_them() -> None:
    for body, unread_body_length, expected_status in (
        (nested_body(5_000), None, 400),
        (b"", 40_000_000, 413),
    ):
        status, headers, journal = refused_reply_and_journal(body, unread_body_length)

        assert status == expected_status
        assert ("x-should-retry", "false") in headers
        assert journal.count == 0
        assert [failure.kind for failure in journal.failures()] == ["protocol_violation"]
