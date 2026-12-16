"""Unit tests for ``MetricsRegistry`` run tracking: ``usage_for``, retention, concurrency.

Contract under test
-------------------
- ``usage_for(run, prefix)`` sums every ``ModelCallCompleted`` of that run whose
  invocation path starts with the prefix: the invocation and everything beneath it.
  Two invocations of one agent path stay apart; ``()`` means the whole run; another
  run's identical invocation ids never mix in; an unmatched prefix gives zero usage.
- Reading a run the registry does not hold raises ``ConfigurationError`` naming it.
- Past ``maximum_tracked_runs`` the least recently used **finished** run (recorded to
  or read) is dropped, and reading it raises; a running run (an open invocation) is
  never dropped, even past the limit. The global total keeps every event. A limit
  below 1 raises ``ConfigurationError``.
- Recording into two runs from many threads at once loses nothing.
"""

import threading

import pytest

from base_harness.errors import ConfigurationError
from base_harness.observability import (
    AgentRunFinished,
    AgentRunStarted,
    EventScope,
    MetricsRegistry,
    ModelCallCompleted,
)
from base_harness.types import (
    AgentName,
    InvocationIdentifier,
    ModelIdentifier,
    RunIdentifier,
    ThreadId,
    TokenUsage,
)

SUPERVISOR = ("supervisor", "s1")
FIRST_CHECK = ("fact_checker", "f1")
SECOND_CHECK = ("fact_checker", "f2")


def scope_in(run: str, path: tuple[tuple[str, str], ...]) -> EventScope:
    """The scope in ``run`` at ``path``, a tuple of (agent name, invocation id)."""
    return EventScope(
        thread_id=ThreadId("thread"),
        run_identifier=RunIdentifier(run),
        agent_path=tuple(AgentName(agent) for agent, _ in path),
        invocation_path=tuple(InvocationIdentifier(invocation) for _, invocation in path),
    )


def call_in(run: str, path: tuple[tuple[str, str], ...], usage: TokenUsage) -> ModelCallCompleted:
    return ModelCallCompleted(
        scope_in(run, path), 0.0, ModelIdentifier("claude-opus-5-5"), "anthropic", usage, 1.0,
        "end_turn", "", "", (), (), None,
    )  # fmt: skip


def started_in(run: str) -> AgentRunStarted:
    return AgentRunStarted(scope_in(run, (SUPERVISOR,)), 0.0, "react", "", (), None, ())


def finished_in(run: str) -> AgentRunFinished:
    return AgentRunFinished(
        scope_in(run, (SUPERVISOR,)), 0.0, 0, 0, TokenUsage(), 1.0, "succeeded", None
    )


def invocations(*identifiers: str) -> tuple[InvocationIdentifier, ...]:
    return tuple(InvocationIdentifier(identifier) for identifier in identifiers)


def test_usage_for_sums_an_invocation_and_everything_beneath_it() -> None:
    registry = MetricsRegistry(maximum_tracked_runs=16)
    for event in (
        call_in("run-a", (SUPERVISOR,), TokenUsage(1, 0)),  # the loop
        call_in("run-a", (SUPERVISOR,), TokenUsage(2, 0)),  # its gate, same invocation
        call_in("run-a", (SUPERVISOR, FIRST_CHECK), TokenUsage(10, 0)),
        call_in("run-a", (SUPERVISOR, FIRST_CHECK, ("verifier", "v1")), TokenUsage(20, 0)),
        call_in("run-a", (SUPERVISOR, SECOND_CHECK), TokenUsage(100, 0)),
        call_in("run-a", (("supervisor", "s2"),), TokenUsage(1000, 0)),
        call_in("run-b", (SUPERVISOR, FIRST_CHECK), TokenUsage(5000, 0)),
    ):
        registry.record(event)

    run_a = RunIdentifier("run-a")
    assert registry.usage_for(run_a, invocations("s1", "f1")) == TokenUsage(30, 0)
    assert registry.usage_for(run_a, invocations("s1", "f2")) == TokenUsage(100, 0)
    assert registry.usage_for(run_a, invocations("s1")) == TokenUsage(133, 0)
    assert registry.usage_for(run_a, ()) == TokenUsage(1133, 0)
    assert registry.usage_for(run_a, invocations("s1", "f9")) == TokenUsage.ZERO


def test_reading_a_run_the_registry_does_not_hold_raises() -> None:
    registry = MetricsRegistry(maximum_tracked_runs=16)

    with pytest.raises(ConfigurationError, match="run-z"):
        registry.usage_for(RunIdentifier("run-z"), ())

    with pytest.raises(ConfigurationError, match="run-z"):
        registry.snapshot(RunIdentifier("run-z"))


def test_least_recently_used_finished_run_is_dropped_past_the_limit() -> None:
    registry = MetricsRegistry(maximum_tracked_runs=3)

    registry.record(started_in("run-a"))  # run-a keeps an open invocation
    registry.record(call_in("run-a", (SUPERVISOR,), TokenUsage(1, 0)))
    registry.record(call_in("run-b", (SUPERVISOR,), TokenUsage(2, 0)))
    registry.record(call_in("run-c", (SUPERVISOR,), TokenUsage(4, 0)))
    registry.snapshot(RunIdentifier("run-b"))  # reading makes run-b recently used
    registry.record(call_in("run-d", (SUPERVISOR,), TokenUsage(8, 0)))

    assert registry.usage_for(RunIdentifier("run-a"), ()) == TokenUsage(1, 0)
    assert registry.usage_for(RunIdentifier("run-b"), ()) == TokenUsage(2, 0)
    assert registry.usage_for(RunIdentifier("run-d"), ()) == TokenUsage(8, 0)
    assert registry.snapshot().total_usage == TokenUsage(15, 0)

    with pytest.raises(ConfigurationError, match="run-c"):
        registry.usage_for(RunIdentifier("run-c"), ())


def test_running_runs_are_kept_past_the_limit_until_they_finish() -> None:
    registry = MetricsRegistry(maximum_tracked_runs=1)

    registry.record(started_in("run-a"))
    registry.record(started_in("run-b"))
    registry.record(call_in("run-a", (SUPERVISOR,), TokenUsage(1, 0)))

    assert registry.usage_for(RunIdentifier("run-a"), ()) == TokenUsage(1, 0)
    assert registry.usage_for(RunIdentifier("run-b"), ()) == TokenUsage.ZERO

    registry.record(finished_in("run-a"))

    with pytest.raises(ConfigurationError, match="run-a"):
        registry.usage_for(RunIdentifier("run-a"), ())


def test_limit_below_one_raises_configuration_error() -> None:
    with pytest.raises(ConfigurationError, match="maximum_tracked_runs"):
        MetricsRegistry(maximum_tracked_runs=0)


def test_concurrent_recording_loses_nothing() -> None:
    registry = MetricsRegistry(maximum_tracked_runs=16)
    calls = (
        call_in("run-a", (SUPERVISOR,), TokenUsage(1, 1)),
        call_in("run-b", (SUPERVISOR,), TokenUsage(1, 1)),
    )

    def record_many(thread_index: int) -> None:
        for event_index in range(250):
            registry.record(calls[(thread_index + event_index) % 2])

    threads = [threading.Thread(target=record_many, args=(index,)) for index in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    run_a = registry.snapshot(RunIdentifier("run-a"))
    assert registry.snapshot().total_usage == TokenUsage(2000, 2000)
    assert run_a.total_usage == TokenUsage(1000, 1000)
    assert run_a.models["claude-opus-5-5"].call_count == 1000
    assert registry.usage_for(RunIdentifier("run-b"), ()) == TokenUsage(1000, 1000)
