"""Observability settings: trace verbosity, preview length and the optional JSONL export.

Contract
--------
Public names:
- ``ObservabilitySettings(HarnessSettings)``, strict and frozen, with:
  - ``trace_verbosity: TraceVerbosity`` (default ``TraceVerbosity.SUMMARY``; the enum is
    defined once, in ``base_harness.types``);
  - ``max_preview_characters: int`` (default 400, at least 1): the longest preview an
    event carries, applied once by ``EventDispatcher.preview``;
  - ``jsonl_event_path: Path | None`` (default ``None``, meaning no JSONL export).

Invariants:
- These fields are the only definition of the observability defaults; nothing else
  restates them.
- There is no switch to turn metrics off: metrics are always collected.
- Observability never knows prices: they belong to the provider, and each
  ``ModelCallCompleted`` carries its call's cost.

Errors: invalid data fails validation through ``base_harness.config`` (a value below 1
for ``max_preview_characters``, a wrong type, an unknown key).

This module does NOT build sinks (the composition root does) and does NOT configure the
logging module or its colours (``logging_configuration.py``).
"""

from pathlib import Path

from pydantic import Field

from base_harness.config import HarnessSettings
from base_harness.types import TraceVerbosity


class ObservabilitySettings(HarnessSettings):
    """How events are traced, previewed and exported; metrics are always on."""

    trace_verbosity: TraceVerbosity = Field(
        default=TraceVerbosity.SUMMARY,
        description=(
            "How much the trace log shows: silent (nothing), summary (agent runs, tools, "
            "rejected outputs, verdicts and every failure) or full (adds previews, Model: "
            "lines and accepted outputs)."
        ),
    )
    max_preview_characters: int = Field(
        default=400,
        ge=1,
        description="The longest preview of text, arguments, output or feedback in an event.",
    )
    jsonl_event_path: Path | None = Field(
        default=None,
        description="File that receives every event as one JSON line; None means no export.",
    )
