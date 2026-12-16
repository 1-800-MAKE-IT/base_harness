"""Unit tests for ``EventDispatcher`` and the ``EventSink`` protocol.

Contract under test
-------------------
- ``emit`` calls every sink's ``handle`` in the given order.
- A sink that raises an ``Exception`` is logged at ERROR, with its traceback, on the
  ``base_harness.observability`` logger; the following sinks still receive the event and
  ``emit`` does not raise.
- A ``BaseException`` that is not an ``Exception`` (cancellation) propagates.
- ``now()`` returns the injected wall clock's value.
- ``EventDispatcher.silent()`` has no sinks: emitting through it does nothing.
- ``preview`` shortens text and mappings (tool arguments) to the dispatcher's own
  limit; a limit below 1 raises ``ConfigurationError`` at construction.
"""

import asyncio
import logging

import pytest

from base_harness.errors import ConfigurationError
from base_harness.observability import (
    EventDispatcher,
    EventScope,
    HarnessEvent,
    StructuredOutputMissing,
)

EVENT = StructuredOutputMissing(scope=EventScope.unscoped(), occurred_at=1.0, attempt_number=1)
LIMIT = 400


class RecordingSink:
    def __init__(self, name: str, received: list[tuple[str, HarnessEvent]]) -> None:
        self._name = name
        self._received = received

    def handle(self, event: HarnessEvent) -> None:
        self._received.append((self._name, event))


class RaisingSink:
    def __init__(self, error: BaseException) -> None:
        self._error = error

    def handle(self, event: HarnessEvent) -> None:
        del event  # this sink fails whatever it receives
        raise self._error


def test_sinks_receive_the_event_in_order() -> None:
    received: list[tuple[str, HarnessEvent]] = []
    dispatcher = EventDispatcher(
        [RecordingSink("first", received), RecordingSink("second", received)],
        max_preview_characters=LIMIT,
    )

    dispatcher.emit(EVENT)

    assert received == [("first", EVENT), ("second", EVENT)]


def test_raising_sink_is_logged_and_dispatch_continues(caplog: pytest.LogCaptureFixture) -> None:
    received: list[tuple[str, HarnessEvent]] = []
    dispatcher = EventDispatcher(
        [
            RecordingSink("before", received),
            RaisingSink(RuntimeError("sink broke")),
            RecordingSink("after", received),
        ],
        max_preview_characters=LIMIT,
    )

    with caplog.at_level(logging.ERROR, logger="base_harness.observability"):
        dispatcher.emit(EVENT)

    assert received == [("before", EVENT), ("after", EVENT)]

    [record] = caplog.records
    assert record.name == "base_harness.observability"
    assert record.levelno == logging.ERROR
    assert record.exc_info is not None
    assert "RaisingSink" in record.getMessage()
    assert "structured_output_missing" in record.getMessage()


def test_cancellation_from_a_sink_propagates() -> None:
    dispatcher = EventDispatcher(
        [RaisingSink(asyncio.CancelledError())], max_preview_characters=LIMIT
    )

    with pytest.raises(asyncio.CancelledError):
        dispatcher.emit(EVENT)


def test_now_reads_the_injected_wall_clock() -> None:
    dispatcher = EventDispatcher([], max_preview_characters=LIMIT, wall_clock=lambda: 1234.5)

    assert dispatcher.now() == 1234.5


def test_silent_dispatcher_emits_to_nobody(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        EventDispatcher.silent(max_preview_characters=LIMIT).emit(EVENT)

    assert caplog.records == []


def test_preview_uses_the_dispatcher_limit_for_text_and_mappings() -> None:
    dispatcher = EventDispatcher.silent(max_preview_characters=12)

    assert dispatcher.preview("Analyse  the\nsales") == "Analyse the…"
    assert dispatcher.preview({"query": "SELECT 1"}) == '{"query": "…'
    assert dispatcher.preview("short") == "short"


def test_preview_limit_below_one_raises_configuration_error() -> None:
    with pytest.raises(ConfigurationError, match="max_preview_characters"):
        EventDispatcher.silent(max_preview_characters=0)
