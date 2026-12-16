"""The metrics sink: forwards every event to a ``MetricsRegistry``.

Contract
--------
Public names:
- ``MetricsSink(registry: MetricsRegistry)``: satisfies ``EventSink`` structurally (no
  inheritance). ``handle(event)`` calls ``registry.record(event)`` and nothing else.

Inputs and outputs: events in; the registry's aggregates change. The registry is
injected, so the composition root and ``AgentResult.usage`` read the same instance.

Errors: whatever ``MetricsRegistry.record`` raises (the dispatcher isolates it).

Invariants: thread-safe, because the registry is; the sink keeps no state of its own.

This module does NOT aggregate (``metrics_registry.py`` does) and is always wired by
``build_event_dispatcher``: there is no switch to turn metrics off.
"""

from base_harness.observability.events import HarnessEvent
from base_harness.observability.metrics_registry import MetricsRegistry


class MetricsSink:
    """Feeds each event into the injected metrics registry."""

    def __init__(self, registry: MetricsRegistry) -> None:
        self._registry = registry

    def handle(self, event: HarnessEvent) -> None:
        """Record ``event`` in the registry."""
        self._registry.record(event)
