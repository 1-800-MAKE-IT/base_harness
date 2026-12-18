"""The JSONL event sink: appends every event to a file as one JSON object per line.

Contract
--------
Public names:
- ``JsonlEventSink(path: Path)``: creates the parent directories and opens ``path`` for
  appending (UTF-8, line-feed line endings on every platform) at construction. It
  satisfies ``EventSink`` structurally.
  - ``handle(event)`` writes one line ``{"event": <event_name>, "scope": {"thread_id",
    "run_identifier", "agent_path": [...], "invocation_path": [...]}, "occurred_at",
    ...every other field}``, with ``TokenUsage`` values as dicts of their five counts
    (five-minute and one-hour cache writes apart), tuples as lists, sorted keys and
    non-ASCII text kept; then flushes. Writing and flushing happen under a
    ``threading.Lock``, so concurrent events never interleave.
  - ``close()`` closes the file; calling it again does nothing.

Errors:
- ``ConfigurationError`` (with the path in ``details``) when the directory or file
  cannot be created or opened, and when ``handle`` is called after ``close()``.
- ``ValueError`` from ``json`` for a non-finite float (never written as invalid JSON);
  the dispatcher logs and isolates it.

Invariants: the file is only appended to, never truncated; each line is complete JSON.

This module does NOT rotate files or filter events; the composition root closes the
sink (``build_event_dispatcher`` returns it among the closeables).
"""

import dataclasses
import json
import threading
from pathlib import Path

from base_harness.errors import ConfigurationError
from base_harness.observability.events import HarnessEvent, event_name


class JsonlEventSink:
    """Appends events to a JSONL file, one flushed line per event."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._file = path.open("a", encoding="utf-8", newline="\n")
        except OSError as error:
            raise ConfigurationError(
                "The JSONL event file cannot be opened for appending.",
                hint="Point `jsonl_event_path` at a writable file in a writable directory.",
                details={"jsonl_event_path": str(path)},
            ) from error

    # ---- Writing ----

    def handle(self, event: HarnessEvent) -> None:
        """Append ``event`` as one JSON line and flush it."""
        record = {"event": event_name(event), **dataclasses.asdict(event)}
        line = json.dumps(record, sort_keys=True, ensure_ascii=False, allow_nan=False)

        with self._lock:
            if self._file.closed:
                raise ConfigurationError(
                    "An event reached the JSONL sink after it was closed.",
                    hint="Close the sinks only after the last run has finished.",
                    details={"jsonl_event_path": str(self._path)},
                )

            self._file.write(line + "\n")
            self._file.flush()

    # ---- Closing ----

    def close(self) -> None:
        """Close the file; later calls do nothing."""
        with self._lock:
            self._file.close()
