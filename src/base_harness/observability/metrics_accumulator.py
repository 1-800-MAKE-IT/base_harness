"""Aggregation of events into mutable counters for one scope (one run, or the whole process).

Contract
--------
Public names (internal to ``observability``; not re-exported by the package):
- ``MetricsAccumulator()``: empty counters.
  - ``record(event) -> None`` adds one event:
    - ``ModelCallCompleted``: its usage to the total, its model and its agent path, and
      its cost to its model (starting at ``0.0``; ``None if either is None else total +
      cost``), plus one call (with latency) to both; ``ModelCallFailed``: one call
      (with latency) and one failure to both.
    - ``ToolCallCompleted``: one call, its duration and (on failure) one failure to the
      tool, and one tool call (and failure) to the agent path.
    - ``AgentRunFinished``: one run (and one failed run on failure) to the agent path,
      and **no usage**, which repeats the model calls beneath it.
    - ``AgentRunStarted``: its prompt version labels.
    - Output rejections, accepted outputs and gate verdicts. Other events add nothing.
      Agent paths are joined with ``/``; an empty path is not counted per agent.
  - ``snapshot() -> MetricsSnapshot``: an immutable copy of every counter, with
    ``total_estimated_cost`` summed over the models by the same rule.

Not thread-safe on its own (``MetricsRegistry`` calls it under its lock); raises nothing.
This module does NOT route events to runs (``MetricsRegistry`` does).
"""

from collections.abc import Iterable
from dataclasses import dataclass, field, fields

from base_harness.config import HarnessDataModel
from base_harness.observability.events import (
    AgentRunFinished,
    AgentRunStarted,
    GateVerdictIssued,
    HarnessEvent,
    ModelCallCompleted,
    ModelCallFailed,
    StructuredOutputAccepted,
    StructuredOutputRejected,
    ToolCallCompleted,
)
from base_harness.observability.metrics_snapshot import (
    AgentMetrics,
    MetricsSnapshot,
    ModelMetrics,
    OutputMetrics,
    ToolMetrics,
)
from base_harness.types import TokenUsage

# ---- Mutable counters (field names mirror the snapshot models) ----


@dataclass(slots=True)
class _ModelCounters:
    usage: TokenUsage = TokenUsage.ZERO
    call_count: int = 0
    failure_count: int = 0
    latency_total_seconds: float = 0.0
    latency_maximum_seconds: float = 0.0
    estimated_cost: float | None = 0.0


@dataclass(slots=True)
class _AgentCounters:
    usage: TokenUsage = TokenUsage.ZERO
    run_count: int = 0
    failed_run_count: int = 0
    model_call_count: int = 0
    model_failure_count: int = 0
    tool_call_count: int = 0
    tool_failure_count: int = 0


@dataclass(slots=True)
class _ToolCounters:
    call_count: int = 0
    failure_count: int = 0
    duration_total_seconds: float = 0.0


@dataclass(slots=True)
class _OutputCounters:
    rejected_count: int = 0
    accepted_count: int = 0
    gate_approved_count: int = 0
    gate_rejected_count: int = 0


# ---- Accumulator ----


@dataclass(slots=True)
class MetricsAccumulator:
    """Mutable counters for one aggregation scope; callers serialise access."""

    total_usage: TokenUsage = TokenUsage.ZERO
    models: dict[str, _ModelCounters] = field(default_factory=dict)
    agents: dict[str, _AgentCounters] = field(default_factory=dict)
    tools: dict[str, _ToolCounters] = field(default_factory=dict)
    outputs: _OutputCounters = field(default_factory=_OutputCounters)
    prompt_version_labels: set[str] = field(default_factory=set)

    def record(self, event: HarnessEvent) -> None:
        """Add one event to the counters (see the module contract for each type)."""
        agent_path = event.scope.agent_path
        agent = _AgentCounters()  # thrown away when the event has no agent path
        if agent_path:
            agent = self.agents.setdefault("/".join(agent_path), agent)

        match event:
            case ModelCallCompleted() | ModelCallFailed():
                self._record_model_call(event, agent)
            case ToolCallCompleted():
                tool = self.tools.setdefault(event.tool_name, _ToolCounters())
                failure_count = 0 if event.succeeded else 1
                tool.call_count += 1
                tool.failure_count += failure_count
                tool.duration_total_seconds += event.duration_seconds
                agent.tool_call_count += 1
                agent.tool_failure_count += failure_count
            case AgentRunStarted():
                self.prompt_version_labels.update(event.prompt_version_labels)
            case AgentRunFinished():
                agent.run_count += 1
                agent.failed_run_count += 0 if event.outcome == "succeeded" else 1
            case StructuredOutputRejected():
                self.outputs.rejected_count += 1
            case StructuredOutputAccepted():
                self.outputs.accepted_count += 1
            case GateVerdictIssued(approved=True):
                self.outputs.gate_approved_count += 1
            case GateVerdictIssued(approved=False):
                self.outputs.gate_rejected_count += 1

    def _record_model_call(
        self, event: ModelCallCompleted | ModelCallFailed, agent: _AgentCounters
    ) -> None:
        """Count one answered or failed model call; add usage and cost only for answered ones."""
        model = self.models.setdefault(event.model_identifier, _ModelCounters())
        model.call_count += 1
        model.latency_total_seconds += event.latency_seconds
        model.latency_maximum_seconds = max(model.latency_maximum_seconds, event.latency_seconds)
        agent.model_call_count += 1

        if isinstance(event, ModelCallFailed):
            model.failure_count += 1
            agent.model_failure_count += 1
            return

        self.total_usage += event.usage
        model.usage += event.usage
        model.estimated_cost = _added_cost(model.estimated_cost, event.estimated_cost)
        agent.usage += event.usage

    # ---- Snapshot ----

    def snapshot(self) -> MetricsSnapshot:
        """Return an immutable copy of every counter."""
        models = {key: _frozen(ModelMetrics, counters) for key, counters in self.models.items()}

        return MetricsSnapshot(
            total_usage=self.total_usage,
            models=models,
            agents={key: _frozen(AgentMetrics, counters) for key, counters in self.agents.items()},
            tools={key: _frozen(ToolMetrics, counters) for key, counters in self.tools.items()},
            outputs=_frozen(OutputMetrics, self.outputs),
            total_estimated_cost=_total_cost(models.values()),
            prompt_version_labels=tuple(sorted(self.prompt_version_labels)),
        )


# ---- Helpers ----


def _added_cost(total: float | None, cost: float | None) -> float | None:
    """``None`` if either is ``None``, otherwise their sum."""
    return None if total is None or cost is None else total + cost


def _total_cost(models: Iterable[ModelMetrics]) -> float | None:
    """The models' costs summed with ``_added_cost``, starting at ``0.0``."""
    total_cost: float | None = 0.0

    for model in models:
        total_cost = _added_cost(total_cost, model.estimated_cost)

    return total_cost


def _frozen[MetricsT: HarnessDataModel](
    metrics_type: type[MetricsT],
    counters: _ModelCounters | _AgentCounters | _ToolCounters | _OutputCounters,
) -> MetricsT:
    """Validate the counters' field values (same names) into their frozen snapshot model."""
    field_names = [counter_field.name for counter_field in fields(counters)]
    values = {field_name: getattr(counters, field_name) for field_name in field_names}

    return metrics_type.model_validate(values)
