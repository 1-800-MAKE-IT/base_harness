"""Unit tests for ``EventScope`` and the ``HarnessEvent`` union with its JSONL names.

Contract under test
-------------------
- ``EventScope.__post_init__`` raises ``ValueError`` when ``invocation_path`` and
  ``agent_path`` differ in length; equal lengths are accepted.
- ``EventScope.unscoped()`` has ``None`` thread and run ids and empty paths.
- ``HarnessEvent`` is the union of exactly the fifteen contract event types.
- ``event_name(event)`` is the snake_case class name, for every event type.

``event_name`` depends only on the event's class, so instances are created without
field values (``object.__new__``); every other test builds complete events.
"""

from typing import get_args

import pytest

from base_harness.observability import EventScope, HarnessEvent, event_name
from base_harness.types import AgentName, InvocationIdentifier, RunIdentifier, ThreadId

EXPECTED_EVENT_NAMES = {
    "AgentRunStarted": "agent_run_started",
    "AgentRunFinished": "agent_run_finished",
    "ModelCallStarted": "model_call_started",
    "ModelCallCompleted": "model_call_completed",
    "ModelCallFailed": "model_call_failed",
    "ModelCallRetried": "model_call_retried",
    "ModelRefusalFallbackUsed": "model_refusal_fallback_used",
    "ToolCallStarted": "tool_call_started",
    "ToolCallCompleted": "tool_call_completed",
    "StructuredOutputRejected": "structured_output_rejected",
    "StructuredOutputMissing": "structured_output_missing",
    "StructuredOutputAccepted": "structured_output_accepted",
    "GateVerdictIssued": "gate_verdict_issued",
    "SubagentDelegationStarted": "subagent_delegation_started",
    "SubagentDelegationFinished": "subagent_delegation_finished",
}


# ---- EventScope ----


def test_paths_of_different_lengths_raise_value_error() -> None:
    with pytest.raises(ValueError, match="one entry per agent_path entry"):
        EventScope(
            thread_id=ThreadId("t"),
            run_identifier=RunIdentifier("r"),
            agent_path=(AgentName("analyst"), AgentName("fact_checker")),
            invocation_path=(InvocationIdentifier("i1"),),
        )


def test_paths_of_equal_length_are_accepted() -> None:
    scope = EventScope(
        thread_id=ThreadId("t"),
        run_identifier=RunIdentifier("r"),
        agent_path=(AgentName("analyst"),),
        invocation_path=(InvocationIdentifier("i1"),),
    )

    assert scope.agent_path == ("analyst",)


def test_unscoped_has_no_ids_and_empty_paths() -> None:
    assert EventScope.unscoped() == EventScope(
        thread_id=None, run_identifier=None, agent_path=(), invocation_path=()
    )


# ---- Union and names ----


def test_union_holds_exactly_the_contract_event_types() -> None:
    union_names = {event_type.__name__ for event_type in get_args(HarnessEvent)}

    assert union_names == set(EXPECTED_EVENT_NAMES)


@pytest.mark.parametrize("event_type", get_args(HarnessEvent), ids=lambda t: t.__name__)
def test_event_name_is_the_snake_case_class_name(event_type: type[HarnessEvent]) -> None:
    event = object.__new__(event_type)

    assert event_name(event) == EXPECTED_EVENT_NAMES[event_type.__name__]
