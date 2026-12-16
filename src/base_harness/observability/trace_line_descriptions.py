"""The wording of each event's trace lines, before verbosity and indentation are applied.

Contract
--------
Public names (internal to ``observability``; ``trace_formatting.py`` is the user):
- ``describe_event(event) -> tuple[TraceLine, ...]``: the lines of one event, worded as
  in the trace format of ``docs/contracts/runtime.md``. Model and tool calls are worded
  in ``trace_call_lines.py``; agent runs, outputs, gate verdicts and delegations here.
  - ``> Entering agent <name> (<kind>)`` shows ``[thread 3f2a…]`` (four characters),
    then, on the root agent's line only (an agent path of at most one entry), the run's
    ``label: <run label>`` and ``tags: <tags>``, then ``prompts: <labels>``; each part
    only when present. Its ``Task:`` preview is full-only.
  - ``< Finished agent`` gives the outcome, counts and total input and output tokens.
  - Accepted outputs are full-only; failures, with their error codes, always show.

This module does NOT apply verbosity, shorten previews or indent (``trace_formatting``
does) and raises nothing.
"""

from collections.abc import Sequence

from base_harness.observability import events
from base_harness.observability.trace_call_lines import (
    ModelCallEvent,
    ToolCallEvent,
    describe_model_call,
    describe_tool_call,
)
from base_harness.observability.trace_line import TraceLine, outcome_text, preview_line

_THREAD_PREVIEW_CHARACTERS = 4

# Runtime unions (usable with isinstance) that group the remaining events by area.
_AgentRunEvent = events.AgentRunStarted | events.AgentRunFinished
_OutputEvent = (
    events.StructuredOutputRejected
    | events.StructuredOutputMissing
    | events.StructuredOutputAccepted
    | events.GateVerdictIssued
)
_DelegationEvent = events.SubagentDelegationStarted | events.SubagentDelegationFinished

# ---- Dispatch by area ----


def describe_event(event: events.HarnessEvent) -> tuple[TraceLine, ...]:
    """Return the lines that describe ``event`` (see the module contract)."""
    if isinstance(event, _AgentRunEvent):
        return _describe_agent_run(event)

    if isinstance(event, ModelCallEvent):
        return describe_model_call(event)

    if isinstance(event, ToolCallEvent):
        return describe_tool_call(event)

    if isinstance(event, _OutputEvent):
        return _describe_output(event)

    return _describe_delegation(event)


# ---- Agent runs ----


def _describe_agent_run(event: _AgentRunEvent) -> tuple[TraceLine, ...]:
    agent_path = event.scope.agent_path
    agent_name = agent_path[-1] if agent_path else "(unscoped)"

    if isinstance(event, events.AgentRunFinished):
        outcome = outcome_text(event.outcome == "succeeded", event.error_code)
        usage = event.usage
        finished = (
            f"< Finished agent {agent_name}: {outcome} | {event.model_call_count} model "
            f"calls | {event.tool_call_count} tool calls | in {usage.total_input_tokens} / "
            f"out {usage.output_tokens} | {event.duration_seconds:.1f} s"
        )
        return (TraceLine(finished, boundary=True),)

    entering = _entering_text(event, agent_name)

    return (TraceLine(entering, boundary=True), *preview_line("Task", event.task_preview))


def _entering_text(event: events.AgentRunStarted, agent_name: str) -> str:
    """The ``> Entering agent ...`` text (see the module contract)."""
    thread_id = event.scope.thread_id
    thread = ""
    if thread_id is not None:
        ellipsis = "…" if len(thread_id) > _THREAD_PREVIEW_CHARACTERS else ""
        thread = f" [thread {thread_id[:_THREAD_PREVIEW_CHARACTERS]}{ellipsis}]"

    is_root = len(event.scope.agent_path) <= 1
    run_label = f" label: {event.run_label}" if is_root and event.run_label is not None else ""
    run_tags = _listed("tags", event.run_tags if is_root else ())
    prompts = _listed("prompts", event.prompt_version_labels)

    return (
        f"> Entering agent {agent_name} ({event.agent_kind}){thread}{run_label}{run_tags}{prompts}"
    )


def _listed(name: str, values: Sequence[str]) -> str:
    """`` <name>: a, b``, or nothing when there are no values."""
    return f" {name}: {', '.join(values)}" if values else ""


# ---- Outputs, gate verdicts and delegations ----


def _describe_output(event: _OutputEvent) -> tuple[TraceLine, ...]:
    match event:
        case events.StructuredOutputRejected():
            rejected = f"Output rejected (attempt {event.attempt_number})"
            return (TraceLine(rejected, event.feedback_preview),)
        case events.StructuredOutputMissing():
            return (TraceLine(f"Output missing (attempt {event.attempt_number})"),)
        case events.StructuredOutputAccepted():
            return (TraceLine(f"Output accepted: {event.output_model_name}", full_only=True),)
        case events.GateVerdictIssued():
            verdict = "APPROVED" if event.approved else "REJECTED"
            return (TraceLine(f"Gate: {verdict}", event.feedback_preview, separator=" - "),)


def _describe_delegation(event: _DelegationEvent) -> tuple[TraceLine, ...]:
    if isinstance(event, events.SubagentDelegationStarted):
        return (TraceLine(f"Delegating to {event.subagent_name}", event.task_preview),)

    outcome = outcome_text(event.succeeded, event.error_code)

    return (TraceLine(f"Delegation to {event.subagent_name}: {outcome}"),)
