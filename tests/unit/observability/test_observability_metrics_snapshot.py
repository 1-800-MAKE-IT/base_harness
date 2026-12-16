"""Unit tests for ``MetricsSnapshot``: ``usage_by_model`` and ``render_summary``.

Contract under test
-------------------
- ``usage_by_model()`` maps each neutral model id (as requested in the events) to its
  token usage, as a read-only mapping.
- ``render_summary()`` is multi-line text with tokens (``in`` = total input, cache read
  and write shown), calls and counts per model, agent path and tool, sorted by key, and
  never a cost; an empty snapshot renders every section empty.
- Snapshots are frozen: assigning a field raises.
"""

import pydantic
import pytest

from base_harness.observability import (
    EventScope,
    MetricsRegistry,
    ModelCallCompleted,
    ToolCallCompleted,
)
from base_harness.types import (
    AgentName,
    InvocationIdentifier,
    ModelIdentifier,
    RunIdentifier,
    ThreadId,
    TokenUsage,
    ToolCallIdentifier,
    ToolName,
)

SCOPE = EventScope(
    ThreadId("t"), RunIdentifier("r"), (AgentName("analyst"),), (InvocationIdentifier("i"),)
)
OPUS = ModelIdentifier("claude-opus-5-5")
HAIKU = ModelIdentifier("claude-haiku-4-5-20251001")


def completed(model: ModelIdentifier, usage: TokenUsage, latency: float) -> ModelCallCompleted:
    return ModelCallCompleted(
        SCOPE, 0.0, model, "bedrock", usage, latency, "end_turn", "", "", (), (), None
    )


def filled_registry() -> MetricsRegistry:
    registry = MetricsRegistry(maximum_tracked_runs=16)
    registry.record(completed(OPUS, TokenUsage(100, 50, 20, 300), 2.0))
    registry.record(completed(OPUS, TokenUsage(10, 5), 1.0))
    registry.record(completed(HAIKU, TokenUsage(7, 3), 0.5))
    registry.record(
        ToolCallCompleted(
            SCOPE, 0.0, ToolName("calculator"), ToolCallIdentifier("toolu"), True, None, 0.125, ""
        )
    )
    return registry


def test_usage_by_model_is_keyed_by_neutral_ids() -> None:
    usage_by_model = filled_registry().snapshot().usage_by_model()

    assert dict(usage_by_model) == {
        OPUS: TokenUsage(110, 55, 20, 300),
        HAIKU: TokenUsage(7, 3),
    }
    with pytest.raises(TypeError):
        usage_by_model[OPUS] = TokenUsage()  # type: ignore[index]  # read-only on purpose


def test_render_summary_lists_tokens_calls_and_counts() -> None:
    assert filled_registry().snapshot().render_summary() == "\n".join(
        [
            "Tokens: in 437 (cache read 300, write 20) | out 58",
            "Models:",
            "  claude-haiku-4-5-20251001: 1 calls (0 failed, 0 retried) | in 7 (cache read 0, "
            "write 0) | out 3 | latency mean 0.50 s, max 0.50 s",
            "  claude-opus-5-5: 2 calls (0 failed, 0 retried) | in 430 (cache read 300, write "
            "20) | out 55 | latency mean 1.50 s, max 2.00 s",
            "Agents:",
            "  analyst: 0 runs (0 failed) | 3 model calls (0 failed) | 1 tool calls (0 failed) "
            "| in 437 / out 58",
            "Tools:",
            "  calculator: 1 calls (0 failed) | 0.12 s total",
            "Outputs: 0 accepted | 0 rejected | 0 missing | gate 0 approved, 0 rejected",
            "Refusal fallbacks: 0 | delegations: 0 (0 failed)",
        ]
    )


def test_empty_snapshot_renders_empty_sections() -> None:
    assert MetricsRegistry(maximum_tracked_runs=16).snapshot().render_summary() == "\n".join(
        [
            "Tokens: in 0 (cache read 0, write 0) | out 0",
            "Models:",
            "Agents:",
            "Tools:",
            "Outputs: 0 accepted | 0 rejected | 0 missing | gate 0 approved, 0 rejected",
            "Refusal fallbacks: 0 | delegations: 0 (0 failed)",
        ]
    )


def test_snapshot_is_frozen() -> None:
    snapshot = MetricsRegistry(maximum_tracked_runs=16).snapshot()

    with pytest.raises(pydantic.ValidationError):
        snapshot.delegation_count = 3  # type: ignore[misc]  # frozen on purpose
