"""The thread-safe metrics registry: per-run, per-model, per-agent and per-invocation aggregates.

Contract
--------
Public names:
- ``MetricsRegistry(*, maximum_tracked_runs: int = 1024)``; a limit below 1 raises
  ``ConfigurationError``. Every method holds one ``threading.Lock``.
  - ``record(event) -> None``: adds the event to the global total and, when
    ``scope.run_identifier`` is set, to that run (see ``metrics_accumulator.py`` for what
    each event type adds). Events without a run identifier count only in the global
    total. Token usage comes **only** from ``ModelCallCompleted``, never from
    ``AgentRunFinished`` (which would double count). Each run also indexes the usage of
    its ``ModelCallCompleted`` events by ``scope.invocation_path``.
  - ``snapshot(run_identifier: RunIdentifier | None = None) -> MetricsSnapshot``:
    ``None`` gives the global snapshot; an unknown (or evicted) run gives an empty one.
  - ``usage_for(run_identifier, invocation_path_prefix) -> TokenUsage``: the sum of every
    ``ModelCallCompleted`` usage in that run whose ``invocation_path`` starts with the
    prefix (``()`` = the whole run): the invocation and everything beneath it (its gate,
    structured-output retries, refused calls, fallbacks and subagent invocations, failed
    ones included). An unknown run, or a prefix that matches nothing, gives zero usage.

Invariants:
- At most ``maximum_tracked_runs`` runs are kept. Recording to, or reading, a run makes
  it the most recently used; past the limit the least recently used run is dropped
  (the global total keeps its events).
- Metrics are in-process only: nothing is persisted, so after a resume they cover only
  the calls made since.

This module does NOT know prices, does NOT log, and does NOT receive events by itself
(``MetricsSink`` forwards them).
"""

import threading
from collections import OrderedDict
from dataclasses import dataclass, field

from base_harness.errors import ConfigurationError
from base_harness.observability.events import HarnessEvent, ModelCallCompleted
from base_harness.observability.metrics_accumulator import MetricsAccumulator
from base_harness.observability.metrics_snapshot import MetricsSnapshot
from base_harness.types import InvocationIdentifier, RunIdentifier, TokenUsage

type _InvocationPath = tuple[InvocationIdentifier, ...]


@dataclass(slots=True)
class _TrackedRun:
    """The aggregates of one run, plus its usage indexed by invocation path."""

    metrics: MetricsAccumulator = field(default_factory=MetricsAccumulator)
    usage_by_invocation_path: dict[_InvocationPath, TokenUsage] = field(default_factory=dict)


# ---- Registry ----


class MetricsRegistry:
    """Thread-safe, in-process metrics per run (least recently used runs dropped)."""

    def __init__(self, *, maximum_tracked_runs: int = 1024) -> None:
        if maximum_tracked_runs < 1:
            raise ConfigurationError(
                f"maximum_tracked_runs must be at least 1, not {maximum_tracked_runs}.",
                hint="Pass a positive number of runs to keep metrics for.",
            )

        self._maximum_tracked_runs = maximum_tracked_runs
        self._lock = threading.Lock()
        self._global_metrics = MetricsAccumulator()
        self._runs: OrderedDict[RunIdentifier, _TrackedRun] = OrderedDict()

    # ---- Recording ----

    def record(self, event: HarnessEvent) -> None:
        """Aggregate one event globally and, when it has a run identifier, for its run."""
        run_identifier = event.scope.run_identifier

        with self._lock:
            self._global_metrics.record(event)

            if run_identifier is None:
                return

            tracked_run = self._tracked_run_for_recording(run_identifier)
            tracked_run.metrics.record(event)

            if isinstance(event, ModelCallCompleted):
                invocation_path = event.scope.invocation_path
                usage_so_far = tracked_run.usage_by_invocation_path.get(
                    invocation_path, TokenUsage.ZERO
                )
                tracked_run.usage_by_invocation_path[invocation_path] = usage_so_far + event.usage

    def _tracked_run_for_recording(self, run_identifier: RunIdentifier) -> _TrackedRun:
        """Return the run's aggregates, creating them and evicting the oldest run if needed."""
        tracked_run = self._runs.get(run_identifier)

        if tracked_run is not None:
            self._runs.move_to_end(run_identifier)
            return tracked_run

        tracked_run = _TrackedRun()
        self._runs[run_identifier] = tracked_run

        if len(self._runs) > self._maximum_tracked_runs:
            self._runs.popitem(last=False)

        return tracked_run

    # ---- Reading ----

    def snapshot(self, run_identifier: RunIdentifier | None = None) -> MetricsSnapshot:
        """Return the metrics of one run (empty when unknown), or global ones for ``None``."""
        with self._lock:
            if run_identifier is None:
                return self._global_metrics.snapshot()

            tracked_run = self._tracked_run_for_reading(run_identifier)

            if tracked_run is None:
                return MetricsAccumulator().snapshot()

            return tracked_run.metrics.snapshot()

    def usage_for(
        self,
        run_identifier: RunIdentifier,
        invocation_path_prefix: tuple[InvocationIdentifier, ...],
    ) -> TokenUsage:
        """Sum the run's model-call usage whose invocation path starts with the prefix."""
        with self._lock:
            tracked_run = self._tracked_run_for_reading(run_identifier)

            if tracked_run is None:
                return TokenUsage.ZERO

            prefix_length = len(invocation_path_prefix)
            total_usage = TokenUsage.ZERO

            for invocation_path, usage in tracked_run.usage_by_invocation_path.items():
                if invocation_path[:prefix_length] == invocation_path_prefix:
                    total_usage += usage

            return total_usage

    def _tracked_run_for_reading(self, run_identifier: RunIdentifier) -> _TrackedRun | None:
        """Return the run's aggregates (marking the run recently used), or ``None``."""
        tracked_run = self._runs.get(run_identifier)

        if tracked_run is not None:
            self._runs.move_to_end(run_identifier)

        return tracked_run
