"""A thread-safe journal of what crossed the fake Claude wire, and of what went wrong.

Contract
--------
``RequestJournal``, guarded by one lock:
- ``record_request(request)`` appends a ``RecordedRequest``;
- ``record_failure(description)`` appends one sentence about a request the server
  refused or could not answer (no route, a bad body, a protocol violation, a policy
  that raised);
- ``requests``: every recorded request, oldest first;
- ``failures``: every recorded failure, oldest first;
- ``assert_no_failures()`` raises ``AssertionError`` listing every failure, if any;
- ``clear()`` forgets every request and failure.

Invariants
----------
- Every member is safe to call from the server's handler threads and the test thread
  at the same time; readers receive immutable snapshots (tuples).
- Entries are kept in arrival order and never modified.

This module does not decide what is recorded: the request handler does.
"""

import threading

from base_harness.testing.recorded_request import RecordedRequest


class RequestJournal:
    """The requests that reached the fake server, and the failures it flagged."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requests: list[RecordedRequest] = []
        self._failures: list[str] = []

    # ---- Recording --------------------------------------------------------------------

    def record_request(self, request: RecordedRequest) -> None:
        """Append one request."""
        with self._lock:
            self._requests.append(request)

    def record_failure(self, description: str) -> None:
        """Append one failure description."""
        with self._lock:
            self._failures.append(description)

    # ---- Reading ----------------------------------------------------------------------

    @property
    def requests(self) -> tuple[RecordedRequest, ...]:
        """Every recorded request, oldest first."""
        with self._lock:
            return tuple(self._requests)

    @property
    def failures(self) -> tuple[str, ...]:
        """Every recorded failure, oldest first."""
        with self._lock:
            return tuple(self._failures)

    def assert_no_failures(self) -> None:
        """Raise ``AssertionError`` listing every recorded failure, if there is any."""
        failures = self.failures
        if not failures:
            return

        listed_failures = "\n".join(f"- {failure}" for failure in failures)

        raise AssertionError(
            f"The fake Claude server flagged {len(failures)} request(s):\n{listed_failures}"
        )

    # ---- Reset ------------------------------------------------------------------------

    def clear(self) -> None:
        """Forget every recorded request and failure."""
        with self._lock:
            self._requests.clear()
            self._failures.clear()
