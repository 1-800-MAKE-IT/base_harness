"""Immutable metrics snapshots: per model, per agent path, per tool, outputs and totals.

Contract
--------
Public names (all strict, frozen ``HarnessDataModel``s, built by ``MetricsAccumulator``):
- ``ModelMetrics``: ``usage``; ``call_count`` (every request answered or failed) and
  ``failure_count``; ``latency_total_seconds`` and ``latency_maximum_seconds``
  (answered and failed calls); ``estimated_cost``: the sum
  of the model's call costs, ``None`` once any of its calls had no price.
- ``AgentMetrics``: ``usage``; ``run_count`` and ``failed_run_count`` (finished
  invocations); ``model_call_count``, ``model_failure_count``; ``tool_call_count``,
  ``tool_failure_count``. Counts only events of that exact agent path.
- ``ToolMetrics``: ``call_count``, ``failure_count`` and ``duration_total_seconds``.
- ``OutputMetrics``: ``rejected_count``, ``accepted_count``, ``gate_approved_count`` and
  ``gate_rejected_count``.
- ``MetricsSnapshot``: ``total_usage``; ``models`` (keyed by neutral model id),
  ``agents`` (keyed by agent path joined with ``/``) and ``tools`` (keyed by tool name),
  each a ``FrozenMapping``; ``outputs``; ``total_estimated_cost``: the sum over the
  models, ``None`` if any model's cost is ``None``, and ``0.0`` with no models.
  ``prompt_version_labels``: every prompt version the agents used, sorted, once each.
  ``summary_lines() -> tuple[str, ...]`` is the CLI summary and the only formatter: one
  line per model, sorted by model id, then one ``total:`` line, each giving the calls,
  total input tokens (with cache reads), output tokens and ``cost $0.1234`` or
  ``cost unknown``.

Invariants: token usage and cost come only from ``ModelCallCompleted`` events; snapshots
never change after construction.

This module does NOT aggregate events (``metrics_accumulator.py`` does) and raises only
Pydantic validation errors for wrongly typed construction (a programming error).
"""

from base_harness.config import FrozenMapping, HarnessDataModel
from base_harness.types import TokenUsage

# ---- Nested metrics ----


class ModelMetrics(HarnessDataModel):
    """Calls, failures, latency, token usage and estimated cost of one model."""

    usage: TokenUsage
    call_count: int
    failure_count: int
    latency_total_seconds: float
    latency_maximum_seconds: float
    estimated_cost: float | None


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
    """Structured output rejections and acceptances, and gate verdicts."""

    rejected_count: int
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
    total_estimated_cost: float | None
    prompt_version_labels: tuple[str, ...]

    def summary_lines(self) -> tuple[str, ...]:
        """Return one line per model, sorted by model id, then one total line."""
        lines: list[str] = []

        for model_identifier, model in sorted(self.models.items()):
            usage = model.usage
            lines.append(
                f"{model_identifier}: {model.call_count} calls, {usage.total_input_tokens} "
                f"input tokens ({usage.cache_read_input_tokens} cache reads), "
                f"{usage.output_tokens} output tokens, {_cost_text(model.estimated_cost)}"
            )

        total_call_count = sum(model.call_count for model in self.models.values())
        total_usage = self.total_usage
        lines.append(
            f"total: {total_call_count} calls, {total_usage.total_input_tokens} input tokens "
            f"({total_usage.cache_read_input_tokens} cache reads), {total_usage.output_tokens} "
            f"output tokens, {_cost_text(self.total_estimated_cost)}"
        )

        return tuple(lines)


def _cost_text(cost: float | None) -> str:
    """``cost unknown`` for ``None``, otherwise ``cost $<cost with four decimals>``."""
    if cost is None:
        return "cost unknown"

    return f"cost ${cost:.4f}"
