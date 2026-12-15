"""A thread-safe, append-only journal of what crossed the fake Claude wire.

Contract
--------
- ``ServerFailureKind``: ``"protocol_violation"`` (the request broke the Messages
  protocol; answered HTTP 400), ``"script_exhausted"`` (a ``ScriptedPolicy`` ran out),
  ``"simulation_error"`` (any other ``FakeClaudeError`` raised while answering) or
  ``"unexpected_exception"`` (any other exception inside the server); the last three
  are answered HTTP 500.
- ``ServerFailure``: frozen dataclass ``{kind, description}``: one flagged request,
  which the code under test or the simulation got wrong.
- ``describe_exception(error) -> str``: the error type and message, then its three
  innermost traceback frames, on one line (used as a failure description).
- ``RequestJournal``:
  - ``record(request)`` appends a ``RecordedRequest``;
  - ``requests()`` returns every recorded request, oldest first;
  - ``last()`` returns the newest request, raising ``EmptyJournalError`` (an
    ``AssertionError``) when nothing was recorded;
  - ``count`` is the number of recorded requests;
  - ``record_failure(failure)`` / ``failures()`` track server-side failures;
  - ``script_exhausted()`` is true once any ``"script_exhausted"`` failure is recorded;
  - ``assert_no_failures()`` raises ``FakeClaudeError`` listing every failure;
  - ``clear()`` forgets requests and failures.

Invariants
----------
- All members are safe to call from the server's handler threads and the test thread
  at the same time; readers always receive immutable snapshots (tuples).
- Records are appended in arrival order and never modified.

This module does not decide what is recorded: the server's exchange does.
"""

import threading
import traceback
from dataclasses import dataclass
from typing import Literal

from base_harness.testing.recorded_request import RecordedRequest
from base_harness.testing.testing_errors import EmptyJournalError, FakeClaudeError

type ServerFailureKind = Literal[
    "protocol_violation",
    "script_exhausted",
    "simulation_error",
    "unexpected_exception",
]

TRACEBACK_FRAME_LIMIT = 3


@dataclass(frozen=True, slots=True)
class ServerFailure:
    """One flagged request: a protocol violation (400) or a simulation failure (500)."""

    kind: ServerFailureKind
    description: str


def describe_exception(error: BaseException) -> str:
    """The error type and message, then the innermost traceback frames."""
    frames = traceback.extract_tb(error.__traceback__)[-TRACEBACK_FRAME_LIMIT:]
    locations = [f"{frame.filename}:{frame.lineno} in {frame.name}" for frame in frames]

    description = f"{type(error).__name__}: {error}"
    if locations:
        description += " | traceback, innermost first: " + " <- ".join(reversed(locations))

    return description


class RequestJournal:
    """Thread-safe, append-only record of requests and server-side failures."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._requests: list[RecordedRequest] = []
        self._failures: list[ServerFailure] = []

    # ---- Requests ---------------------------------------------------------------------

    def record(self, request: RecordedRequest) -> None:
        """Append one request to the journal."""
        with self._lock:
            self._requests.append(request)

    def requests(self) -> tuple[RecordedRequest, ...]:
        """Every recorded request, oldest first."""
        with self._lock:
            return tuple(self._requests)

    def last(self) -> RecordedRequest:
        """The most recent request; raises ``EmptyJournalError`` when there is none."""
        with self._lock:
            if not self._requests:
                raise EmptyJournalError(
                    "The fake Claude journal is empty: no request reached the server. "
                    "Check that the client's base_url points at the fake server."
                )

            return self._requests[-1]

    @property
    def count(self) -> int:
        """How many requests were recorded."""
        with self._lock:
            return len(self._requests)

    # ---- Failures ---------------------------------------------------------------------

    def record_failure(self, failure: ServerFailure) -> None:
        """Append one server-side failure."""
        with self._lock:
            self._failures.append(failure)

    def failures(self) -> tuple[ServerFailure, ...]:
        """Every recorded server-side failure, oldest first."""
        with self._lock:
            return tuple(self._failures)

    def script_exhausted(self) -> bool:
        """Whether a scripted policy ran out of responses at least once.

        A method rather than a property: type checkers narrow ``assert not
        journal.flag`` on properties and would then flag later checks as unreachable.
        """
        return any(failure.kind == "script_exhausted" for failure in self.failures())

    def assert_no_failures(self) -> None:
        """Raise ``FakeClaudeError`` describing every recorded failure, if any."""
        failures = self.failures()
        if not failures:
            return

        descriptions = "\n".join(
            f"- [{failure.kind}] {failure.description}" for failure in failures
        )

        raise FakeClaudeError(
            f"The fake Claude server failed {len(failures)} time(s):\n{descriptions}"
        )

    # ---- Reset ------------------------------------------------------------------------

    def clear(self) -> None:
        """Forget every recorded request and failure."""
        with self._lock:
            self._requests.clear()
            self._failures.clear()
