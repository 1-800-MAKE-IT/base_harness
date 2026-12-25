"""Unit tests for ``EventDispatcher`` and the ``EventSink`` protocol.

Contract under test
-------------------
- ``emit`` calls every sink's ``handle`` with each event, in the given order.
- A sink that raises is logged with ``logger.exception`` on the
  ``base_harness.observability`` logger; the other sinks still receive the event and
  ``emit`` does not raise.
- ``preview`` returns a single-line preview truncated to ``max_preview_characters``
  (ending in ``"…"``), and serialises a mapping with
  ``json.dumps(sort_keys=True, default=str, ensure_ascii=False)`` before truncating it.

The sinks are small recording classes, and the log is captured by pytest's real
logging handler.
"""

import logging

import pytest

from base_harness.observability import (
    EventDispatcher,
    EventScope,
    HarnessEvent,
    StructuredOutputAccepted,
    StructuredOutputRejected,
)
from base_harness.types import AgentName, RunIdentifier, ThreadId

SCOPE = EventScope(ThreadId("thread-1"), RunIdentifier("run-1"), (AgentName("analyst"),))
ACCEPTED = StructuredOutputAccepted(SCOPE, 1.0, "AnalysisReport")
REJECTED = StructuredOutputRejected(SCOPE, 2.0, "field.path: Field required")


# ---- Sinks ----


class RecordingSink:
    def __init__(self, name: str, received: list[tuple[str, HarnessEvent]]) -> None:
        self._name = name
        self._received = received

    def handle(self, event: HarnessEvent) -> None:
        self._received.append((self._name, event))


class RaisingSink:
    def handle(self, event: HarnessEvent) -> None:
        raise RuntimeError(f"sink broke on {type(event).__name__}")


# ---- Tests ----


def test_every_sink_receives_each_event_in_order() -> None:
    received: list[tuple[str, HarnessEvent]] = []
    dispatcher = EventDispatcher(
        [RecordingSink("first", received), RecordingSink("second", received)],
        max_preview_characters=400,
    )

    dispatcher.emit(ACCEPTED)
    dispatcher.emit(REJECTED)

    assert received == [
        ("first", ACCEPTED),
        ("second", ACCEPTED),
        ("first", REJECTED),
        ("second", REJECTED),
    ]


def test_failing_sink_is_logged_and_the_others_still_run(
    caplog: pytest.LogCaptureFixture,
) -> None:
    received: list[tuple[str, HarnessEvent]] = []
    dispatcher = EventDispatcher(
        [RecordingSink("before", received), RaisingSink(), RecordingSink("after", received)],
        max_preview_characters=400,
    )

    with caplog.at_level(logging.ERROR, logger="base_harness.observability"):
        dispatcher.emit(ACCEPTED)

    assert received == [("before", ACCEPTED), ("after", ACCEPTED)]

    [record] = caplog.records
    assert record.name == "base_harness.observability"
    assert record.levelno == logging.ERROR
    assert record.exc_info is not None
    assert "RaisingSink" in record.getMessage()
    assert "structured_output_accepted" in record.getMessage()


def test_preview_truncates_text_and_serialises_a_mapping() -> None:
    dispatcher = EventDispatcher([], max_preview_characters=12)

    assert dispatcher.preview("short") == "short"
    assert dispatcher.preview("Analyse  the\nsales figures") == "Analyse the…"
    assert dispatcher.preview({"query": "SELECT 1", "limit": 5}) == '{"limit": 5…'
    assert (
        EventDispatcher([], max_preview_characters=400).preview(
            {"query": "SELECT 'café'", "limit": 5}
        )
        == '{"limit": 5, "query": "SELECT \'café\'"}'
    )
