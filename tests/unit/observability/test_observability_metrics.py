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
- Every event type reaches its own counters, checked on one whole snapshot;
  ``AgentRunFinished.usage`` adds nothing (it repeats the model calls).
"""

from base_harness.observability import (
    AgentRunFinished,
    AgentRunStarted,
    EventScope,
    GateVerdictIssued,
    MetricsRegistry,
    MetricsSnapshot,
    ModelCallCompleted,
    ModelCallFailed,
    StructuredOutputAccepted,
    StructuredOutputRejected,
    ToolCallCompleted,
)
from base_harness.observability.metrics_snapshot import (
    AgentMetrics,
    ModelMetrics,
    OutputMetrics,
    ToolMetrics,
)
from base_harness.types import (
    AgentName,
    ModelIdentifier,
    RunIdentifier,
    ThreadId,
    TokenUsage,
    ToolCallIdentifier,
    ToolName,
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
        None,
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


def test_each_event_type_reaches_its_own_counters() -> None:
    scope = EventScope(ThreadId("thread-1"), RUN_A, (AgentName("analyst"),))
    nested_scope = EventScope(scope.thread_id, RUN_A, (AgentName("lead"), AgentName("analyst")))
    call = ToolCallIdentifier("toolu_1")
    registry = MetricsRegistry()

    for event in (
        ModelCallFailed(scope, 0.0, OPUS, "anthropic", "model.overloaded", 3.0),
        completed(RUN_A, OPUS, FIRST_USAGE, 0.25),
        AgentRunFinished(nested_scope, 0.0, "succeeded", 0, TokenUsage.ZERO, 1.0, None),
        ToolCallCompleted(scope, 0.0, ToolName("add"), call, True, 0.5, "3"),
        ToolCallCompleted(scope, 0.0, ToolName("add"), call, False, 0.25, "Failed."),
        StructuredOutputRejected(scope, 0.0, "Fix it."),
        StructuredOutputAccepted(scope, 0.0, "Answer"),
        StructuredOutputAccepted(scope, 0.0, "Answer"),
        GateVerdictIssued(scope, 0.0, False, "Recount."),
        GateVerdictIssued(scope, 0.0, False, "Recount."),
        GateVerdictIssued(scope, 0.0, True, ""),
        AgentRunStarted(scope, 0.0, "react", "Count.", ("b@v1", "a@v1"), None, None, ()),
        AgentRunStarted(scope, 0.0, "react", "Count.", ("b@v1",), None, None, ()),
        AgentRunFinished(scope, 0.0, "succeeded", 1, FIRST_USAGE, 4.0, None),
        AgentRunFinished(scope, 0.0, "failed", 0, FIRST_USAGE, 4.0, "model.overloaded"),
    ):
        registry.record(event)

    assert registry.snapshot() == MetricsSnapshot(
        total_usage=FIRST_USAGE,
        models={
            OPUS: ModelMetrics(
                usage=FIRST_USAGE,
                call_count=2,
                failure_count=1,
                latency_total_seconds=4.0,
                latency_maximum_seconds=3.0,
                estimated_cost=0.25,
            )
        },
        agents={
            "analyst": AgentMetrics(
                usage=FIRST_USAGE,
                run_count=2,
                failed_run_count=1,
                model_call_count=2,
                model_failure_count=1,
                tool_call_count=2,
                tool_failure_count=1,
            ),
            "lead/analyst": AgentMetrics(
                usage=TokenUsage.ZERO,
                run_count=1,
                failed_run_count=0,
                model_call_count=0,
                model_failure_count=0,
                tool_call_count=0,
                tool_failure_count=0,
            ),
        },
        tools={"add": ToolMetrics(call_count=2, failure_count=1, duration_total_seconds=0.75)},
        outputs=OutputMetrics(
            rejected_count=1, accepted_count=2, gate_approved_count=1, gate_rejected_count=2
        ),
        total_estimated_cost=0.25,
        prompt_version_labels=("a@v1", "b@v1"),
    )
