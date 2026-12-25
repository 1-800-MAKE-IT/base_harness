"""The event dispatcher: fans each event out to the injected sinks and owns the previews.

Contract
--------
Public names:
- ``EventSink`` (``Protocol``): ``handle(event: HarnessEvent) -> None``. Sinks satisfy
  it structurally (no inheritance) and must be thread-safe.
- ``EventDispatcher(sinks: Sequence[EventSink], *, max_preview_characters: int)``; the
  composition root passes ``ObservabilitySettings.max_preview_characters`` (at least 1,
  checked by the settings):
  - ``emit(event) -> None`` calls every sink's ``handle`` in the given order. A sink that
    raises an ``Exception`` is logged with ``logger.exception`` on the
    ``base_harness.observability`` logger, and the next sink still runs; ``emit`` never
    raises such an exception. ``BaseException``s that are not ``Exception``s
    (cancellation, ``KeyboardInterrupt``) propagate.
  - ``preview(value: str | Mapping[str, object]) -> str``: the one way emitters make a
    ``*_preview`` field, and the only place previews are truncated. Every whitespace
    run (newlines and tabs included) becomes one space, both ends are stripped and
    unprintable characters are dropped, so text from a model or a tool can neither send
    escape codes to a terminal nor fail to encode. A result longer than
    ``max_preview_characters`` is cut to one character less (trailing whitespace dropped)
    followed by ``"…"``. A mapping (tool arguments) is first serialised with
    ``json.dumps(sort_keys=True, default=str, ensure_ascii=False)`` (non-ASCII text kept).

Invariants:
- The sinks are copied into a tuple at construction and never change, so ``emit`` is
  thread-safe whenever the sinks are.
- Observability never breaks a run: a broken sink loses its own output only.

This module does NOT choose sinks (the composition root does) and does NOT format or
aggregate events.
"""

import json
import logging
from collections.abc import Mapping, Sequence
from typing import Protocol

from base_harness.observability.events import HarnessEvent, event_name

_logger = logging.getLogger("base_harness.observability")

_ELLIPSIS = "…"

# ---- Sink protocol ----


class EventSink(Protocol):
    """Anything that receives observability events; implementations must be thread-safe."""

    def handle(self, event: HarnessEvent) -> None:
        """Receive one event."""
        ...


# ---- Dispatcher ----


class EventDispatcher:
    """Fans events out to sinks in order; a failing sink is logged, never raised."""

    def __init__(self, sinks: Sequence[EventSink], *, max_preview_characters: int) -> None:
        self._sinks: tuple[EventSink, ...] = tuple(sinks)
        self._max_preview_characters = max_preview_characters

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

    def preview(self, value: str | Mapping[str, object]) -> str:
        """Return the single-line preview of text or of a mapping, within the limit."""
        if isinstance(value, str):
            return _preview_text(value, self._max_preview_characters)

        return _preview_mapping(value, self._max_preview_characters)


# ---- Previews ----


def _preview_text(text: str, limit: int) -> str:
    """Return ``text`` on one line, cut to at most ``limit`` characters with ``"…"``."""
    words = " ".join(text.split())
    single_line = "".join(character for character in words if character.isprintable())

    if len(single_line) <= limit:
        return single_line

    kept_text = single_line[: limit - 1].rstrip()

    return kept_text + _ELLIPSIS


def _preview_mapping(mapping: Mapping[str, object], limit: int) -> str:
    """Return ``mapping`` as sorted single-line JSON, cut like ``_preview_text``."""
    json_text = json.dumps(dict(mapping), sort_keys=True, default=str, ensure_ascii=False)

    return _preview_text(json_text, limit)
