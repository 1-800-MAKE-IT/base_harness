"""Aggregation of events into mutable counters for one scope (one run, or the whole process).

Contract
--------
Public names (internal to ``observability``; not re-exported by the package):
- ``MetricsAccumulator()``: empty counters.
  - ``record(event) -> None`` adds one event:
    - ``ModelCallCompleted``: its usage to the total, its model and its agent path, plus
      one call (with latency) to both; ``ModelCallFailed``: one call (with latency) and
      one failure to both; ``ModelCallRetried``: one retry to its model.
    - ``ToolCallCompleted``: one call, its duration and (on failure) one failure to the
      tool, and one tool call (and failure) to the agent path.
    - ``AgentRunFinished``: one run (and one failed run on failure) to the agent path,
      and **no usage**, which repeats the model calls beneath it.
    - Output rejections, missing and accepted outputs, gate verdicts, refusal fallbacks
      and delegations (started; failed on an unsuccessful finish). Other events add
      nothing. Agent paths are joined with ``/``; an empty path is not counted per agent.
  - ``snapshot() -> MetricsSnapshot``: an immutable copy of every counter.

Invariants: not thread-safe on its own; ``MetricsRegistry`` calls it under its lock.
This module does NOT route events to runs or answer ``usage_for`` (the registry does)
and raises nothing for well-typed events.
"""

from dataclasses import dataclass, field, fields

from pydantic import BaseModel

from base_harness.observability.events import (
    AgentRunFinished,
    GateVerdictIssued,
    HarnessEvent,
    ModelCallCompleted,
    ModelCallFailed,
    ModelCallRetried,
    ModelRefusalFallbackUsed,
    StructuredOutputAccepted,
    StructuredOutputMissing,
    StructuredOutputRejected,
    SubagentDelegationFinished,
    SubagentDelegationStarted,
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
    retry_count: int = 0
    latency_count: int = 0
    latency_total_seconds: float = 0.0
    latency_maximum_seconds: float = 0.0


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
    missing_count: int = 0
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
    refusal_fallback_count: int = 0
    delegation_count: int = 0
    delegation_failure_count: int = 0

    def record(self, event: HarnessEvent) -> None:
        """Add one event to the counters (see the module contract for each type)."""
        agent_path = event.scope.agent_path
        agent = _AgentCounters()  # thrown away when the event has no agent path
        if agent_path:
            agent = self.agents.setdefault("/".join(agent_path), agent)

        match event:
            case ModelCallCompleted() | ModelCallFailed():
                self._record_model_call(event, agent)
            case ModelCallRetried():
                self.models.setdefault(event.model_identifier, _ModelCounters()).retry_count += 1
            case ToolCallCompleted():
                tool = self.tools.setdefault(event.tool_name, _ToolCounters())
                failure_count = 0 if event.succeeded else 1
                tool.call_count += 1
                tool.failure_count += failure_count
                tool.duration_total_seconds += event.duration_seconds
                agent.tool_call_count += 1
                agent.tool_failure_count += failure_count
            case AgentRunFinished():
                agent.run_count += 1
                agent.failed_run_count += 0 if event.outcome == "succeeded" else 1
            case _:
                self._record_count(event)

    def _record_model_call(
        self, event: ModelCallCompleted | ModelCallFailed, agent: _AgentCounters
    ) -> None:
        """Count one answered or failed model call; add usage only for answered ones."""
        model = self.models.setdefault(event.model_identifier, _ModelCounters())
        model.call_count += 1
        model.latency_count += 1
        model.latency_total_seconds += event.latency_seconds
        model.latency_maximum_seconds = max(model.latency_maximum_seconds, event.latency_seconds)
        agent.model_call_count += 1

        if isinstance(event, ModelCallFailed):
            model.failure_count += 1
            agent.model_failure_count += 1
            return

        self.total_usage += event.usage
        model.usage += event.usage
        agent.usage += event.usage

    def _record_count(self, event: HarnessEvent) -> None:
        """Count outputs, gate verdicts, refusal fallbacks and delegations."""
        match event:
            case StructuredOutputRejected():
                self.outputs.rejected_count += 1
            case StructuredOutputMissing():
                self.outputs.missing_count += 1
            case StructuredOutputAccepted():
                self.outputs.accepted_count += 1
            case GateVerdictIssued(approved=True):
                self.outputs.gate_approved_count += 1
            case GateVerdictIssued(approved=False):
                self.outputs.gate_rejected_count += 1
            case ModelRefusalFallbackUsed():
                self.refusal_fallback_count += 1
            case SubagentDelegationStarted():
                self.delegation_count += 1
            case SubagentDelegationFinished(succeeded=False):
                self.delegation_failure_count += 1

    # ---- Snapshot ----

    def snapshot(self) -> MetricsSnapshot:
        """Return an immutable copy of every counter."""
        return MetricsSnapshot(
            total_usage=self.total_usage,
            models={key: _frozen(ModelMetrics, counters) for key, counters in self.models.items()},
            agents={key: _frozen(AgentMetrics, counters) for key, counters in self.agents.items()},
            tools={key: _frozen(ToolMetrics, counters) for key, counters in self.tools.items()},
            outputs=_frozen(OutputMetrics, self.outputs),
            refusal_fallback_count=self.refusal_fallback_count,
            delegation_count=self.delegation_count,
            delegation_failure_count=self.delegation_failure_count,
        )


def _frozen[MetricsT: BaseModel](
    metrics_type: type[MetricsT],
    counters: _ModelCounters | _AgentCounters | _ToolCounters | _OutputCounters,
) -> MetricsT:
    """Validate the counters' field values (same names) into their frozen snapshot model."""
    field_names = [counter_field.name for counter_field in fields(counters)]
    values = {field_name: getattr(counters, field_name) for field_name in field_names}

    return metrics_type.model_validate(values)
