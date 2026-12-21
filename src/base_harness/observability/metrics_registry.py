"""The thread-safe metrics registry: process totals plus one aggregate per running run.

Contract
--------
Public names:
- ``MetricsRegistry()``: empty. One ``threading.Lock`` guards every method.
  - ``record(event) -> None``: adds the event to the process accumulator and to the run
    accumulator for ``event.scope.run_identifier``, created on first use (see
    ``metrics_accumulator.py`` for what each event type adds). Token usage and cost come
    **only** from ``ModelCallCompleted``, never from ``AgentRunFinished`` (which would
    double count).
  - ``snapshot(run_identifier: RunIdentifier | None = None) -> MetricsSnapshot``: the
    process totals for ``None``; one run's metrics otherwise, or an empty snapshot for a
    run the registry does not hold.
  - ``finish_run(run_identifier) -> MetricsSnapshot``: removes the run's accumulator and
    returns its snapshot (an empty snapshot if the run is unknown). The process totals
    keep every event.

Invariants:
- A run's aggregate lives until ``finish_run`` removes it; nothing else drops it.
- Metrics are in-process only: nothing is persisted, so after a resume they cover only
  the calls made since.

This module does NOT know prices (each event carries its cost), does NOT log, raises
nothing and does NOT receive events by itself (``MetricsSink`` forwards them).
"""

import threading

from base_harness.observability.events import HarnessEvent
from base_harness.observability.metrics_accumulator import MetricsAccumulator
from base_harness.observability.metrics_snapshot import MetricsSnapshot
from base_harness.types import RunIdentifier


class MetricsRegistry:
    """Thread-safe, in-process metrics: process totals plus one aggregate per run."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._process_metrics = MetricsAccumulator()
        self._run_metrics: dict[RunIdentifier, MetricsAccumulator] = {}

    # ---- Recording ----

    def record(self, event: HarnessEvent) -> None:
        """Aggregate one event in the process totals and in its run."""
        run_identifier = event.scope.run_identifier

        with self._lock:
            self._process_metrics.record(event)

            run_metrics = self._run_metrics.get(run_identifier)
            if run_metrics is None:
                run_metrics = MetricsAccumulator()
                self._run_metrics[run_identifier] = run_metrics

            run_metrics.record(event)

    # ---- Reading ----

    def snapshot(self, run_identifier: RunIdentifier | None = None) -> MetricsSnapshot:
        """Return the process totals for ``None``, else the run's metrics (empty if unknown)."""
        with self._lock:
            if run_identifier is None:
                return self._process_metrics.snapshot()

            run_metrics = self._run_metrics.get(run_identifier, MetricsAccumulator())

            return run_metrics.snapshot()

    def finish_run(self, run_identifier: RunIdentifier) -> MetricsSnapshot:
        """Remove the run's aggregate and return its snapshot (empty if unknown)."""
        with self._lock:
            run_metrics = self._run_metrics.pop(run_identifier, MetricsAccumulator())

            return run_metrics.snapshot()
