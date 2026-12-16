"""The event dispatcher: fans each emitted event out to the injected sinks, isolating failures.

Contract
--------
Public names:
- ``EventSink`` (``Protocol``): ``handle(event: HarnessEvent) -> None``. Sinks satisfy
  it structurally (no inheritance) and must be thread-safe.
- ``EventDispatcher(sinks: Sequence[EventSink], *, wall_clock: Callable[[], float] =
  time.time)``:
  - ``emit(event) -> None`` calls every sink's ``handle`` in the given order. A sink that
    raises an ``Exception`` is logged at ERROR, with its traceback, on the
    ``base_harness.observability`` logger, and dispatch continues with the next sink;
    ``emit`` itself never raises such an exception. ``BaseException``s that are not
    ``Exception``s (cancellation, ``KeyboardInterrupt``) propagate.
  - ``now() -> float`` returns ``wall_clock()``, the value emitters put in
    ``occurred_at``.
  - ``EventDispatcher.silent()`` (classmethod): a dispatcher with no sinks, for tests.

Invariants:
- The sinks are copied into a tuple at construction and never change, so ``emit`` is
  thread-safe whenever the sinks are.
- Observability never breaks a run: a broken sink loses its own output only.

This module does NOT choose sinks (``dispatcher_factory.py`` does) and does NOT format
or aggregate events.
"""

import logging
import time
from collections.abc import Callable, Sequence
from typing import Protocol

from base_harness.observability.events import HarnessEvent, event_name

_logger = logging.getLogger("base_harness.observability")

# ---- Sink protocol ----


class EventSink(Protocol):
    """Anything that receives observability events; implementations must be thread-safe."""

    def handle(self, event: HarnessEvent) -> None:
        """Receive one event."""
        ...


# ---- Dispatcher ----


class EventDispatcher:
    """Fans events out to sinks in order; a failing sink is logged, never raised."""

    def __init__(
        self,
        sinks: Sequence[EventSink],
        *,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        self._sinks: tuple[EventSink, ...] = tuple(sinks)
        self._wall_clock = wall_clock

    @classmethod
    def silent(cls) -> "EventDispatcher":
        """Return a dispatcher with no sinks (for tests)."""
        return cls(())

    def now(self) -> float:
        """Return the current wall-clock time, for ``occurred_at``."""
        return self._wall_clock()

    def emit(self, event: HarnessEvent) -> None:
        """Send ``event`` to every sink in order, logging and skipping sinks that raise."""
        for sink in self._sinks:
            try:
                sink.handle(event)
            except Exception:
                _logger.exception(
                    "Event sink %s failed to handle a %s event; the remaining sinks "
                    "still receive it.",
                    type(sink).__name__,
                    event_name(event),
                )
