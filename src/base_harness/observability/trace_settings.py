"""Observability settings: trace verbosity, preview length, metrics retention and JSONL export.

Contract
--------
Public names:
- ``TraceVerbosity``: re-exported from ``base_harness.types`` (its only definition is
  ``types/enumerations.py``): ``silent``, ``summary`` or ``full``.
- ``ObservabilitySettings(HarnessSettings)``, strict and frozen, with:
  - ``trace_verbosity: TraceVerbosity`` (default ``TraceVerbosity.SUMMARY``);
  - ``max_preview_characters: int`` (default 400, at least 1): the longest preview a
    trace line shows;
  - ``maximum_tracked_runs: int`` (default 1024, at least 1): how many runs the
    composition root's ``MetricsRegistry`` keeps (only finished runs are dropped); the
    run budget ledger follows the same retention, through ``MetricsRegistry.is_running``;
  - ``jsonl_event_path: Path | None`` (default ``None``, meaning no JSONL export).

Invariants:
- These fields are the only definition of the observability defaults; nothing else
  restates them.
- There is no switch to turn metrics off: metrics are always collected, because
  ``AgentResult.usage`` reads them.
- Observability never knows prices: they belong to the provider
  (``providers.PriceTable``).

Errors: invalid data fails validation through ``base_harness.config`` (a value below 1
for ``max_preview_characters`` or ``maximum_tracked_runs``, a wrong type, an unknown key).

This module does NOT build sinks (``dispatcher_factory.py``) and does NOT configure the
logging module or its colours (``logging_configuration.py``).
"""

from pathlib import Path

from pydantic import Field

from base_harness.config import HarnessSettings
from base_harness.types import TraceVerbosity

__all__ = ["ObservabilitySettings", "TraceVerbosity"]


class ObservabilitySettings(HarnessSettings):
    """How events are traced, retained and exported; metrics are always on."""

    trace_verbosity: TraceVerbosity = Field(
        default=TraceVerbosity.SUMMARY,
        description=(
            "How much the trace log shows: silent (nothing), summary (agent runs, tools, "
            "delegations, retries, fallbacks, verdicts and every failure) or full (adds "
            "previews, Model: lines and accepted outputs)."
        ),
    )
    max_preview_characters: int = Field(
        default=400,
        ge=1,
        description="The longest preview of text, arguments or output in a trace line.",
    )
    maximum_tracked_runs: int = Field(
        default=1024,
        ge=1,
        description=(
            "How many runs the metrics registry (and the run budget ledger, which follows "
            "the same retention) keeps; only finished runs are dropped, least recently "
            "used first."
        ),
    )
    jsonl_event_path: Path | None = Field(
        default=None,
        description="File that receives every event as one JSON line; None means no export.",
    )
