"""Unit tests for ``base_harness.testing.request_journal``.

Contract under test
-------------------
- ``RequestJournal`` records requests in arrival order; ``requests()`` returns an
  immutable snapshot, ``last()`` the newest record, ``count`` the number of records.
- ``last()`` on an empty journal raises ``EmptyJournalError``, an ``AssertionError``.
- Server failures are tracked separately: ``failures()``, ``script_exhausted()`` and
  ``assert_no_failures()`` (which raises ``FakeClaudeError`` listing them).
- ``clear()`` forgets requests and failures.
- Concurrent ``record`` calls from many threads never lose a record.

These tests are pure: no server, no SDK.
"""

import threading

import pytest

from base_harness.testing.recorded_request import RecordedRequest, build_recorded_request
from base_harness.testing.request_journal import RequestJournal, ServerFailure
from base_harness.testing.testing_errors import EmptyJournalError, FakeClaudeError


def build_request(model: str) -> RecordedRequest:
    return build_recorded_request(
        method="POST",
        path="/anthropic/v1/messages",
        headers=[],
        body={"model": model},
        surface="bedrock_mantle",
    )


def test_empty_journal() -> None:
    journal = RequestJournal()

    assert journal.count == 0
    assert journal.requests() == ()

    with pytest.raises(EmptyJournalError, match="journal is empty"):
        journal.last()

    assert issubclass(EmptyJournalError, AssertionError)


def test_records_keep_arrival_order_and_snapshots_are_stable() -> None:
    journal = RequestJournal()
    journal.record(build_request("first"))
    snapshot = journal.requests()
    journal.record(build_request("second"))

    assert journal.count == 2
    assert [request.model_identifier for request in journal.requests()] == ["first", "second"]
    assert journal.last().model_identifier == "second"
    assert len(snapshot) == 1


def test_failures_are_tracked_and_reported() -> None:
    journal = RequestJournal()
    journal.assert_no_failures()
    assert not journal.script_exhausted()

    journal.record_failure(ServerFailure(kind="simulation_error", description="bad policy"))
    assert not journal.script_exhausted()

    journal.record_failure(ServerFailure(kind="script_exhausted", description="ran out"))
    assert journal.script_exhausted()
    assert len(journal.failures()) == 2

    with pytest.raises(FakeClaudeError, match=r"failed 2 time\(s\)") as raised:
        journal.assert_no_failures()

    assert "[script_exhausted] ran out" in str(raised.value)
    assert "[simulation_error] bad policy" in str(raised.value)


def test_clear_forgets_requests_and_failures() -> None:
    journal = RequestJournal()
    journal.record(build_request("model"))
    journal.record_failure(ServerFailure(kind="script_exhausted", description="ran out"))

    journal.clear()

    assert journal.count == 0
    assert journal.failures() == ()
    assert not journal.script_exhausted()


def test_concurrent_records_are_never_lost() -> None:
    journal = RequestJournal()
    thread_count = 8
    records_per_thread = 200

    def record_many() -> None:
        for _ in range(records_per_thread):
            journal.record(build_request("model"))

    threads = [threading.Thread(target=record_many) for _ in range(thread_count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert journal.count == thread_count * records_per_thread
