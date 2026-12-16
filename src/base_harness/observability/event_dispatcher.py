"""The event dispatcher: fans each emitted event out to the injected sinks, isolating failures.

Contract
--------
Public names:
- ``EventSink`` (``Protocol``): ``handle(event: HarnessEvent) -> None``. Sinks satisfy
  it structurally (no inheritance) and must be thread-safe.
- ``EventDispatcher(sinks: Sequence[EventSink], *, max_preview_characters: int,
  wall_clock: Callable[[], float] = time.time)``; ``build_event_dispatcher`` passes
  ``ObservabilitySettings.max_preview_characters``, the one owner of the preview limit:
  - ``emit(event) -> None`` calls every sink's ``handle`` in the given order. A sink that
    raises an ``Exception`` is logged at ERROR, with its traceback, on the
    ``base_harness.observability`` logger, and dispatch continues with the next sink;
    ``emit`` itself never raises such an exception. ``BaseException``s that are not
    ``Exception``s (cancellation, ``KeyboardInterrupt``) propagate.
  - ``now() -> float`` returns ``wall_clock()``, the value emitters put in
    ``occurred_at``.
  - ``preview(content: str | Mapping[str, object]) -> str``: the one way emitters make a
    ``*_preview`` field: ``preview_text`` for text, ``preview_mapping`` for a mapping
    (tool arguments), both with the dispatcher's limit.
  - ``EventDispatcher.silent(*, max_preview_characters)`` (classmethod): a dispatcher
    with no sinks, for tests.

Errors: ``ConfigurationError`` when ``max_preview_characters`` is below 1.

Invariants:
- The sinks are copied into a tuple at construction and never change, so ``emit`` is
  thread-safe whenever the sinks are.
- Observability never breaks a run: a broken sink loses its own output only.

This module does NOT choose sinks (``dispatcher_factory.py`` does) and does NOT format
or aggregate events.
"""

import logging
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

from base_harness.errors import ConfigurationError
from base_harness.observability.events import HarnessEvent, event_name
from base_harness.observability.text_preview import preview_mapping, preview_text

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
        max_preview_characters: int,
        wall_clock: Callable[[], float] = time.time,
    ) -> None:
        if max_preview_characters < 1:
            raise ConfigurationError(
                f"max_preview_characters must be at least 1, not {max_preview_characters}.",
                hint="Pass ObservabilitySettings.max_preview_characters.",
            )

        self._sinks: tuple[EventSink, ...] = tuple(sinks)
        self._max_preview_characters = max_preview_characters
        self._wall_clock = wall_clock

    @classmethod
    def silent(cls, *, max_preview_characters: int) -> "EventDispatcher":
        """Return a dispatcher with no sinks (for tests)."""
        return cls((), max_preview_characters=max_preview_characters)

    def now(self) -> float:
        """Return the current wall-clock time, for ``occurred_at``."""
        return self._wall_clock()

    def preview(self, content: str | Mapping[str, object]) -> str:
        """Return the single-line preview of text or of a mapping, within the limit."""
        if isinstance(content, str):
            return preview_text(content, self._max_preview_characters)

        return preview_mapping(content, self._max_preview_characters)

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
