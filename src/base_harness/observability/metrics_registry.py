"""The thread-safe metrics registry: per-run, per-model, per-agent and per-invocation aggregates.

Contract
--------
Public names:
- ``MetricsRegistry(*, maximum_tracked_runs: int)``: the composition root passes
  ``ObservabilitySettings.maximum_tracked_runs``; a limit below 1 raises
  ``ConfigurationError``. Every method holds one ``threading.Lock``.
  - ``record(event) -> None``: adds the event to the global total and, when
    ``scope.run_identifier`` is set, to that run (see ``metrics_accumulator.py`` for what
    each event type adds). Events without a run identifier count only in the global
    total. Token usage comes **only** from ``ModelCallCompleted``, never from
    ``AgentRunFinished`` (which would double count). Each run also indexes the usage of
    its ``ModelCallCompleted`` events by ``scope.invocation_path``, and counts its open
    invocations (``AgentRunStarted`` minus ``AgentRunFinished``).
  - ``snapshot(run_identifier: RunIdentifier | None = None) -> MetricsSnapshot``:
    one run's metrics, or the global ones for ``None``.
  - ``usage_for(run_identifier, invocation_path_prefix) -> TokenUsage``: the sum of every
    ``ModelCallCompleted`` usage in that run whose ``invocation_path`` starts with the
    prefix (``()`` = the whole run): the invocation and everything beneath it (its gate,
    structured-output retries, refused calls, fallbacks and subagent invocations, failed
    ones included). A prefix that matches nothing gives zero usage.
  - ``is_running(run_identifier) -> bool``: whether the run has an open invocation
    (``False`` when not held); never raises, never marks the run recently used. The run
    budget ledger uses it to drop only finished runs.

Errors: ``ConfigurationError`` (with ``run_identifier`` and ``maximum_tracked_runs`` in
``details``) when ``snapshot`` or ``usage_for`` names a run the registry does not hold:
no event of that run reached it, or the run finished and was dropped. A read never
returns silently wrong numbers.

Invariants:
- Past ``maximum_tracked_runs`` runs, the least recently used **finished** run (no open
  invocation) is dropped; recording to, or reading, a run makes it the most recently
  used. A running run is never dropped, even past the limit. The global total keeps
  every event.
- Metrics are in-process only: nothing is persisted, so after a resume they cover only
  the calls made since.

This module does NOT know prices, does NOT log, and does NOT receive events by itself
(``MetricsSink`` forwards them).
"""

import threading
from collections import OrderedDict
from dataclasses import dataclass, field

from base_harness.errors import ConfigurationError
from base_harness.observability.events import (
    AgentRunFinished,
    AgentRunStarted,
    HarnessEvent,
    ModelCallCompleted,
)
from base_harness.observability.metrics_accumulator import MetricsAccumulator
from base_harness.observability.metrics_snapshot import MetricsSnapshot
from base_harness.types import InvocationIdentifier, RunIdentifier, TokenUsage

type _InvocationPath = tuple[InvocationIdentifier, ...]

# ---- One run ----


@dataclass(slots=True)
class _TrackedRun:
    """One run's aggregates, its usage by invocation path and its open invocations."""

    metrics: MetricsAccumulator = field(default_factory=MetricsAccumulator)
    usage_by_invocation_path: dict[_InvocationPath, TokenUsage] = field(default_factory=dict)
    open_invocation_count: int = 0

    def record(self, event: HarnessEvent) -> None:
        """Add one event of this run."""
        self.metrics.record(event)

        match event:
            case AgentRunStarted():
                self.open_invocation_count += 1
            case AgentRunFinished():
                self.open_invocation_count = max(self.open_invocation_count - 1, 0)
            case ModelCallCompleted():
                invocation_path = event.scope.invocation_path
                usage_so_far = self.usage_by_invocation_path.get(invocation_path, TokenUsage.ZERO)
                self.usage_by_invocation_path[invocation_path] = usage_so_far + event.usage
            case _:
                pass


# ---- Registry ----


class MetricsRegistry:
    """Thread-safe, in-process metrics per run (least recently used finished runs dropped)."""

    def __init__(self, *, maximum_tracked_runs: int) -> None:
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

            tracked_run = self._runs.get(run_identifier)
            if tracked_run is None:
                tracked_run = _TrackedRun()
                self._runs[run_identifier] = tracked_run

            self._runs.move_to_end(run_identifier)
            tracked_run.record(event)

            self._drop_finished_runs()

    def _drop_finished_runs(self) -> None:
        """Drop least recently used finished runs while more than the limit are held."""
        while len(self._runs) > self._maximum_tracked_runs:
            finished_run_identifier = next(
                (
                    run_identifier
                    for run_identifier, tracked_run in self._runs.items()
                    if tracked_run.open_invocation_count == 0
                ),
                None,
            )

            if finished_run_identifier is None:
                return  # every held run is still running: keep them all

            del self._runs[finished_run_identifier]

    # ---- Reading ----

    def is_running(self, run_identifier: RunIdentifier) -> bool:
        """Return whether the run has an open invocation (``False`` when not held)."""
        with self._lock:
            tracked_run = self._runs.get(run_identifier)

            return tracked_run is not None and tracked_run.open_invocation_count > 0

    def snapshot(self, run_identifier: RunIdentifier | None = None) -> MetricsSnapshot:
        """Return the metrics of one run, or the global ones for ``None``."""
        with self._lock:
            if run_identifier is None:
                return self._global_metrics.snapshot()

            return self._tracked_run_for_reading(run_identifier).metrics.snapshot()

    def usage_for(
        self,
        run_identifier: RunIdentifier,
        invocation_path_prefix: tuple[InvocationIdentifier, ...],
    ) -> TokenUsage:
        """Sum the run's model-call usage whose invocation path starts with the prefix."""
        with self._lock:
            tracked_run = self._tracked_run_for_reading(run_identifier)

            prefix_length = len(invocation_path_prefix)
            total_usage = TokenUsage.ZERO

            for invocation_path, usage in tracked_run.usage_by_invocation_path.items():
                if invocation_path[:prefix_length] == invocation_path_prefix:
                    total_usage += usage

            return total_usage

    def _tracked_run_for_reading(self, run_identifier: RunIdentifier) -> _TrackedRun:
        """Return the run's aggregates, marking the run recently used (see Errors)."""
        tracked_run = self._runs.get(run_identifier)

        if tracked_run is None:
            raise ConfigurationError(
                f"The metrics registry holds no run {run_identifier!r}.",
                hint=(
                    "No event of this run reached the registry (wire a MetricsSink into its "
                    "dispatcher), or it finished and was dropped (raise maximum_tracked_runs)."
                ),
                details={
                    "run_identifier": run_identifier,
                    "maximum_tracked_runs": self._maximum_tracked_runs,
                },
            )

        self._runs.move_to_end(run_identifier)

        return tracked_run
