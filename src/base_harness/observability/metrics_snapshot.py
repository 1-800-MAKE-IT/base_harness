"""Immutable metrics snapshots: per model, per agent path, per tool, outputs and totals.

Contract
--------
Public names (all strict, frozen ``HarnessDataModel``s, built by ``MetricsRegistry``):
- ``ModelMetrics``: ``usage``; ``call_count`` (every request answered or failed),
  ``failure_count``, ``retry_count``; ``latency_count``, ``latency_total_seconds`` and
  ``latency_maximum_seconds`` (answered and failed calls).
- ``AgentMetrics``: ``usage``; ``run_count`` and ``failed_run_count`` (finished
  invocations); ``model_call_count``, ``model_failure_count``; ``tool_call_count``,
  ``tool_failure_count``. Counts only events of that exact agent path.
- ``ToolMetrics``: ``call_count``, ``failure_count`` and ``duration_total_seconds``.
- ``OutputMetrics``: ``rejected_count``, ``missing_count``, ``accepted_count``,
  ``gate_approved_count`` and ``gate_rejected_count``.
- ``MetricsSnapshot``: ``total_usage``; ``models`` (keyed by neutral model id),
  ``agents`` (keyed by agent path joined with ``/``) and ``tools`` (keyed by tool name),
  each a ``FrozenMapping``; ``outputs``; ``refusal_fallback_count``,
  ``delegation_count`` and ``delegation_failure_count``. Members:
  - ``usage_by_model() -> Mapping[ModelIdentifier, TokenUsage]`` (neutral ids), the
    input of ``provider.price_table.cost_of_usage_by_model(...)`` for a caller that wants
    a cost;
  - ``render_summary() -> str``: multi-line text for the CLI (tokens, calls and counts,
    sorted by key; never a cost). ``in`` counts are total input tokens; ``write`` is
    the cache writes of both lifetimes. Every ``usage`` keeps the five-minute and
    one-hour cache writes apart, because the provider prices them differently.

Invariants: token usage comes only from ``ModelCallCompleted`` events; snapshots hold
no prices and never change after construction.

This module does NOT aggregate events (``metrics_registry.py`` does) and raises only
Pydantic validation errors for wrongly typed construction (a programming error).
"""

from collections.abc import Mapping

from base_harness.config import FrozenMapping, HarnessDataModel, ImmutableMapping
from base_harness.types import ModelIdentifier, TokenUsage

# ---- Nested metrics ----


class ModelMetrics(HarnessDataModel):
    """Calls, failures, retries, latency and token usage of one model."""

    usage: TokenUsage
    call_count: int
    failure_count: int
    retry_count: int
    latency_count: int
    latency_total_seconds: float
    latency_maximum_seconds: float


class AgentMetrics(HarnessDataModel):
    """Runs, model calls, tool calls and token usage of one agent path."""

    usage: TokenUsage
    run_count: int
    failed_run_count: int
    model_call_count: int
    model_failure_count: int
    tool_call_count: int
    tool_failure_count: int


class ToolMetrics(HarnessDataModel):
    """Calls, failures and total duration of one tool."""

    call_count: int
    failure_count: int
    duration_total_seconds: float


class OutputMetrics(HarnessDataModel):
    """Structured output attempts and gate verdicts."""

    rejected_count: int
    missing_count: int
    accepted_count: int
    gate_approved_count: int
    gate_rejected_count: int


# ---- Snapshot ----


class MetricsSnapshot(HarnessDataModel):
    """Every metric of one run (or of the whole process) at one moment."""

    total_usage: TokenUsage
    models: FrozenMapping[str, ModelMetrics]
    agents: FrozenMapping[str, AgentMetrics]
    tools: FrozenMapping[str, ToolMetrics]
    outputs: OutputMetrics
    refusal_fallback_count: int
    delegation_count: int
    delegation_failure_count: int

    def usage_by_model(self) -> Mapping[ModelIdentifier, TokenUsage]:
        """Return the token usage of each model, keyed by its neutral id."""
        return ImmutableMapping(
            {
                ModelIdentifier(model_identifier): metrics.usage
                for model_identifier, metrics in self.models.items()
            }
        )

    def render_summary(self) -> str:
        """Return a multi-line, human-readable summary (no costs)."""
        lines = [f"Tokens: {_usage_text(self.total_usage)}", "Models:"]

        for model_identifier, model in sorted(self.models.items()):
            mean_latency = model.latency_total_seconds / max(model.latency_count, 1)
            lines.append(
                f"  {model_identifier}: {model.call_count} calls ({model.failure_count} "
                f"failed, {model.retry_count} retried) | {_usage_text(model.usage)} | "
                f"latency mean {mean_latency:.2f} s, max {model.latency_maximum_seconds:.2f} s"
            )

        lines.append("Agents:")
        for agent_path, agent in sorted(self.agents.items()):
            lines.append(
                f"  {agent_path}: {agent.run_count} runs ({agent.failed_run_count} failed) | "
                f"{agent.model_call_count} model calls ({agent.model_failure_count} failed) | "
                f"{agent.tool_call_count} tool calls ({agent.tool_failure_count} failed) | "
                f"in {agent.usage.total_input_tokens} / out {agent.usage.output_tokens}"
            )

        lines.append("Tools:")
        for tool_name, tool in sorted(self.tools.items()):
            lines.append(
                f"  {tool_name}: {tool.call_count} calls ({tool.failure_count} failed) | "
                f"{tool.duration_total_seconds:.2f} s total"
            )

        outputs = self.outputs
        lines.append(
            f"Outputs: {outputs.accepted_count} accepted | {outputs.rejected_count} rejected | "
            f"{outputs.missing_count} missing | gate {outputs.gate_approved_count} approved, "
            f"{outputs.gate_rejected_count} rejected"
        )
        lines.append(
            f"Refusal fallbacks: {self.refusal_fallback_count} | delegations: "
            f"{self.delegation_count} ({self.delegation_failure_count} failed)"
        )

        return "\n".join(lines)


def _usage_text(usage: TokenUsage) -> str:
    """``in N (cache read R, write W) | out M``, with N the total input tokens."""
    return (
        f"in {usage.total_input_tokens} (cache read {usage.cache_read_input_tokens}, "
        f"write {usage.cache_creation_input_tokens}) | out {usage.output_tokens}"
    )
