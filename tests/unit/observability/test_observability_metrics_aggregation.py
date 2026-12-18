"""Unit tests for ``MetricsRegistry`` aggregation: per run, per model, per agent path, global.

Contract under test
-------------------
- Model calls aggregate per run, per neutral model id (usage, calls, failures, retries,
  latency count, total and maximum) and per agent path joined with ``/``; the global
  snapshot sums every run.
- Events without a run identifier count only in the global total.
- Token usage comes only from ``ModelCallCompleted``: ``AgentRunFinished`` counts runs
  but never adds usage (no double counting).
- Tool calls, output rejections, missing and accepted outputs, gate verdicts, refusal
  fallbacks and delegations are counted; events with an empty agent path are not
  counted per agent.
"""

from base_harness.observability import (
    AgentRunFinished,
    EventScope,
    GateVerdictIssued,
    MetricsRegistry,
    ModelCallCompleted,
    ModelCallFailed,
    ModelCallRetried,
    ModelMetrics,
    ModelRefusalFallbackUsed,
    OutputMetrics,
    StructuredOutputAccepted,
    StructuredOutputMissing,
    StructuredOutputRejected,
    SubagentDelegationFinished,
    SubagentDelegationStarted,
    ToolCallCompleted,
    ToolCallStarted,
    ToolMetrics,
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

OPUS = ModelIdentifier("claude-opus-5-5")
SONNET = ModelIdentifier("claude-sonnet-5-5")
CALCULATOR = ToolName("calculator")
RUN_A = RunIdentifier("run-a")
RUN_B = RunIdentifier("run-b")


def scope(run: RunIdentifier | None, *agent_names: str) -> EventScope:
    return EventScope(
        thread_id=ThreadId("thread"),
        run_identifier=run,
        agent_path=tuple(AgentName(name) for name in agent_names),
        invocation_path=tuple(InvocationIdentifier(f"invocation-{name}") for name in agent_names),
    )


def token_usage(input_count: int, output_count: int) -> TokenUsage:
    return TokenUsage(input_tokens=input_count, output_tokens=output_count)


def completed(
    event_scope: EventScope, usage: TokenUsage, model: ModelIdentifier = OPUS, latency: float = 1.0
) -> ModelCallCompleted:
    return ModelCallCompleted(
        event_scope, 0.0, model, "anthropic", usage, latency, "end_turn", "", "", (), (), None
    )


def tool_completed(event_scope: EventScope, succeeded: bool, duration: float) -> ToolCallCompleted:
    error_code = None if succeeded else "tool.execution_failed"
    return ToolCallCompleted(
        event_scope,
        0.0,
        CALCULATOR,
        ToolCallIdentifier("toolu"),
        succeeded,
        error_code,
        duration,
        "",
    )


def test_model_calls_aggregate_per_run_model_and_agent_path() -> None:
    registry = MetricsRegistry(maximum_tracked_runs=16)
    analyst = scope(RUN_A, "analyst")
    fact_checker = scope(RUN_A, "analyst", "fact_checker")

    registry.record(completed(analyst, token_usage(10, 1), latency=1.0))
    registry.record(completed(analyst, token_usage(5, 2), model=SONNET, latency=3.0))
    registry.record(ModelCallFailed(analyst, 0.0, OPUS, "anthropic", "model.overloaded", 0.5))
    registry.record(ModelCallRetried(analyst, 0.0, OPUS, "anthropic", 1, "model.overloaded", 2.0))
    registry.record(completed(fact_checker, token_usage(100, 10), latency=2.0))
    registry.record(completed(scope(RUN_B, "analyst"), token_usage(7, 7)))

    run_a = registry.snapshot(RUN_A)

    assert run_a.total_usage == token_usage(115, 13)
    assert run_a.models[OPUS] == ModelMetrics(
        usage=token_usage(110, 11),
        call_count=3,
        failure_count=1,
        retry_count=1,
        latency_count=3,
        latency_total_seconds=3.5,
        latency_maximum_seconds=2.0,
    )
    assert run_a.models[SONNET].usage == token_usage(5, 2)
    assert run_a.agents["analyst"].usage == token_usage(15, 3)
    assert run_a.agents["analyst"].model_call_count == 3
    assert run_a.agents["analyst"].model_failure_count == 1
    assert run_a.agents["analyst/fact_checker"].usage == token_usage(100, 10)
    assert registry.snapshot(RUN_B).total_usage == token_usage(7, 7)
    assert registry.snapshot().total_usage == token_usage(122, 20)


def test_events_without_a_run_identifier_count_only_globally() -> None:
    registry = MetricsRegistry(maximum_tracked_runs=16)

    registry.record(completed(scope(RUN_A, "analyst"), token_usage(1, 1)))
    registry.record(completed(scope(None, "judge"), token_usage(3, 4)))

    assert registry.snapshot().total_usage == token_usage(4, 5)
    assert registry.snapshot(RUN_A).total_usage == token_usage(1, 1)


def test_agent_run_finished_counts_runs_but_adds_no_usage() -> None:
    registry = MetricsRegistry(maximum_tracked_runs=16)
    analyst = scope(RUN_A, "analyst")

    registry.record(completed(analyst, token_usage(10, 5)))
    registry.record(
        AgentRunFinished(analyst, 0.0, 1, 0, token_usage(10, 5), 1.0, "succeeded", None)
    )
    registry.record(AgentRunFinished(analyst, 0.0, 1, 0, token_usage(10, 5), 1.0, "failed", "x.y"))

    snapshot = registry.snapshot(RUN_A)
    assert snapshot.total_usage == token_usage(10, 5)
    assert snapshot.agents["analyst"].usage == token_usage(10, 5)
    assert snapshot.agents["analyst"].run_count == 2
    assert snapshot.agents["analyst"].failed_run_count == 1


def test_tools_outputs_verdicts_fallbacks_and_delegations_are_counted() -> None:
    registry = MetricsRegistry(maximum_tracked_runs=16)
    analyst = scope(RUN_A, "analyst")
    fact_checker = AgentName("fact_checker")

    for event in (
        ToolCallStarted(analyst, 0.0, CALCULATOR, ToolCallIdentifier("toolu"), ""),
        tool_completed(analyst, succeeded=True, duration=0.5),
        tool_completed(analyst, succeeded=False, duration=0.25),
        StructuredOutputRejected(analyst, 0.0, 1, ""),
        StructuredOutputRejected(analyst, 0.0, 2, ""),
        StructuredOutputMissing(analyst, 0.0, 1),
        StructuredOutputAccepted(analyst, 0.0, "Report"),
        GateVerdictIssued(analyst, 0.0, False, ""),
        GateVerdictIssued(analyst, 0.0, True, ""),
        ModelRefusalFallbackUsed(analyst, 0.0, OPUS, SONNET, "anthropic", None),
        SubagentDelegationStarted(analyst, 0.0, fact_checker, ""),
        SubagentDelegationFinished(analyst, 0.0, fact_checker, False, "x.y"),
        SubagentDelegationStarted(analyst, 0.0, fact_checker, ""),
        SubagentDelegationFinished(analyst, 0.0, fact_checker, True, None),
    ):
        registry.record(event)

    snapshot = registry.snapshot(RUN_A)
    assert snapshot.tools[CALCULATOR] == ToolMetrics(
        call_count=2, failure_count=1, duration_total_seconds=0.75
    )
    assert snapshot.agents["analyst"].tool_call_count == 2
    assert snapshot.agents["analyst"].tool_failure_count == 1
    assert snapshot.outputs == OutputMetrics(
        rejected_count=2,
        missing_count=1,
        accepted_count=1,
        gate_approved_count=1,
        gate_rejected_count=1,
    )
    assert snapshot.refusal_fallback_count == 1
    assert snapshot.delegation_count == 2
    assert snapshot.delegation_failure_count == 1


def test_events_with_an_empty_agent_path_are_not_counted_per_agent() -> None:
    registry = MetricsRegistry(maximum_tracked_runs=16)

    registry.record(completed(scope(RUN_A), token_usage(2, 2)))

    snapshot = registry.snapshot(RUN_A)
    assert snapshot.total_usage == token_usage(2, 2)
    assert dict(snapshot.agents) == {}
