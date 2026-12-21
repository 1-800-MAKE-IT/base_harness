"""Unit tests for ``MetricsRegistry`` and ``MetricsSnapshot``.

Contract under test
-------------------
- Each model's usage and ``estimated_cost`` are summed from its ``ModelCallCompleted``
  events; one unpriced call (``estimated_cost=None``) makes that model's cost ``None``
  for good, and ``total_estimated_cost`` (the sum over the models) ``None`` too.
- ``snapshot()`` gives the process totals, which span every run; ``snapshot(run)``
  gives one run's metrics.
- ``finish_run(run)`` returns the run's snapshot and removes the run (a later
  ``snapshot(run)`` is empty), while the process totals keep its events.
- ``summary_lines()`` gives one exact line per model, sorted by model id, then the
  ``total:`` line, with ``cost $<four decimals>`` or ``cost unknown``.
"""

from base_harness.observability import EventScope, MetricsRegistry, ModelCallCompleted
from base_harness.types import (
    AgentName,
    ModelIdentifier,
    RunIdentifier,
    ThreadId,
    TokenUsage,
)

RUN_A = RunIdentifier("run-a")
RUN_B = RunIdentifier("run-b")
OPUS = ModelIdentifier("claude-opus-5-5")
HAIKU = ModelIdentifier("claude-haiku-4-5")
FIRST_USAGE = TokenUsage(input_tokens=1000, output_tokens=200, cache_read_input_tokens=3000)
SECOND_USAGE = TokenUsage(input_tokens=10, output_tokens=5)


def completed(
    run_identifier: RunIdentifier,
    model_identifier: ModelIdentifier,
    usage: TokenUsage,
    estimated_cost: float | None,
) -> ModelCallCompleted:
    scope = EventScope(ThreadId("thread-1"), run_identifier, (AgentName("analyst"),))

    return ModelCallCompleted(
        scope, 0.0, model_identifier, "anthropic", usage, estimated_cost, 1.0, "end_turn", "",
        (), None,
    )  # fmt: skip


def test_model_usage_and_cost_are_summed_and_an_unpriced_call_makes_them_unknown() -> None:
    registry = MetricsRegistry()
    registry.record(completed(RUN_A, OPUS, FIRST_USAGE, 0.25))
    registry.record(completed(RUN_A, OPUS, SECOND_USAGE, 0.5))

    priced = registry.snapshot()
    assert priced.models[OPUS].usage == FIRST_USAGE + SECOND_USAGE
    assert priced.models[OPUS].call_count == 2
    assert priced.models[OPUS].estimated_cost == 0.75
    assert priced.total_estimated_cost == 0.75

    registry.record(completed(RUN_A, HAIKU, SECOND_USAGE, None))
    registry.record(completed(RUN_A, HAIKU, SECOND_USAGE, 0.25))

    unpriced = registry.snapshot()
    assert unpriced.models[OPUS].estimated_cost == 0.75
    assert unpriced.models[HAIKU].estimated_cost is None
    assert unpriced.total_estimated_cost is None


def test_process_totals_span_two_runs() -> None:
    registry = MetricsRegistry()
    registry.record(completed(RUN_A, OPUS, FIRST_USAGE, 0.25))
    registry.record(completed(RUN_B, OPUS, SECOND_USAGE, 0.5))

    assert registry.snapshot().total_usage == FIRST_USAGE + SECOND_USAGE
    assert registry.snapshot().models[OPUS].call_count == 2
    assert registry.snapshot(RUN_A).total_usage == FIRST_USAGE
    assert registry.snapshot(RUN_B).total_usage == SECOND_USAGE


def test_finish_run_returns_and_removes_the_run() -> None:
    registry = MetricsRegistry()
    registry.record(completed(RUN_A, OPUS, FIRST_USAGE, 0.25))

    finished = registry.finish_run(RUN_A)

    assert finished.total_usage == FIRST_USAGE
    assert finished.total_estimated_cost == 0.25
    assert registry.snapshot(RUN_A).total_usage == TokenUsage.ZERO
    assert dict(registry.snapshot(RUN_A).models) == {}
    assert registry.snapshot().total_usage == FIRST_USAGE


def test_summary_lines_for_one_priced_and_one_unpriced_model() -> None:
    registry = MetricsRegistry()
    registry.record(completed(RUN_A, OPUS, FIRST_USAGE, 0.125))
    registry.record(completed(RUN_A, HAIKU, SECOND_USAGE, None))

    assert registry.snapshot().summary_lines() == (
        "claude-haiku-4-5: 1 calls, 10 input tokens (0 cache reads), 5 output tokens, cost unknown",
        "claude-opus-5-5: 1 calls, 4000 input tokens (3000 cache reads), 200 output tokens, "
        "cost $0.1250",
        "total: 2 calls, 4010 input tokens (3000 cache reads), 205 output tokens, cost unknown",
    )
