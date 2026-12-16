"""The wording of each event's trace lines, before verbosity and indentation are applied.

Contract
--------
Public names (internal to ``observability``; ``trace_formatting.py`` is the user):
- ``TraceLine``: one line: ``text`` (always shown); ``separator + preview + closing``
  (appended at full verbosity when ``preview`` is not empty); ``full_only`` (shown only
  at full verbosity); ``boundary`` (an agent boundary, not indented as a body line).
- ``describe_event(event) -> tuple[TraceLine, ...]``: the lines of one event, worded as
  in the trace format of ``docs/contracts/runtime.md``. ``ModelCallStarted`` has none;
  ``Model:`` lines, accepted outputs and the labelled previews (``Task:``, ``Thought:``,
  ``Text:``) are full-only; failures, with their error codes, always show at summary.
  ``in`` counts are total input tokens; ``[thread 3f2a…]`` shows four characters.

This module does NOT apply verbosity, shorten previews or indent (``trace_formatting``
does) and raises nothing.
"""

from dataclasses import dataclass

from base_harness.observability import events

_THREAD_PREVIEW_CHARACTERS = 4

# Runtime unions (usable with isinstance) that group the events by area.
_AgentRunEvent = events.AgentRunStarted | events.AgentRunFinished
_ModelCallEvent = (
    events.ModelCallStarted
    | events.ModelCallCompleted
    | events.ModelCallFailed
    | events.ModelCallRetried
    | events.ModelRefusalFallbackUsed
)
_ToolCallEvent = events.ToolCallStarted | events.ToolCallCompleted
_OutputEvent = (
    events.StructuredOutputRejected
    | events.StructuredOutputMissing
    | events.StructuredOutputAccepted
    | events.GateVerdictIssued
)
_DelegationEvent = events.SubagentDelegationStarted | events.SubagentDelegationFinished


@dataclass(frozen=True, slots=True)
class TraceLine:
    """One trace line before verbosity, preview shortening and indentation."""

    text: str
    preview: str = ""
    separator: str = ": "
    closing: str = ""
    full_only: bool = False
    boundary: bool = False


# ---- Dispatch by area ----


def describe_event(event: events.HarnessEvent) -> tuple[TraceLine, ...]:
    """Return the lines that describe ``event`` (see the module contract)."""
    if isinstance(event, _AgentRunEvent):
        return _describe_agent_run(event)

    if isinstance(event, _ModelCallEvent):
        return _describe_model_call(event)

    if isinstance(event, _ToolCallEvent):
        return _describe_tool_call(event)

    if isinstance(event, _OutputEvent):
        return _describe_output(event)

    return _describe_delegation(event)


# ---- Areas ----


def _describe_agent_run(event: _AgentRunEvent) -> tuple[TraceLine, ...]:
    agent_path = event.scope.agent_path
    agent_name = agent_path[-1] if agent_path else "(unscoped)"

    if isinstance(event, events.AgentRunFinished):
        outcome = _outcome_text(event.outcome == "succeeded", event.error_code)
        usage = event.usage
        finished = (
            f"< Finished agent {agent_name}: {outcome} | {event.model_call_count} model "
            f"calls | {event.tool_call_count} tool calls | in {usage.total_input_tokens} / "
            f"out {usage.output_tokens} | {event.duration_seconds:.1f} s"
        )
        return (TraceLine(finished, boundary=True),)

    thread_id = event.scope.thread_id
    thread = ""
    if thread_id is not None:
        ellipsis = "…" if len(thread_id) > _THREAD_PREVIEW_CHARACTERS else ""
        thread = f" [thread {thread_id[:_THREAD_PREVIEW_CHARACTERS]}{ellipsis}]"

    labels = event.prompt_version_labels
    prompts = f" prompts: {', '.join(labels)}" if labels else ""

    entering = f"> Entering agent {agent_name} ({event.agent_kind}){thread}{prompts}"

    return (TraceLine(entering, boundary=True), *_preview_line("Task", event.task_preview))


def _describe_model_call(event: _ModelCallEvent) -> tuple[TraceLine, ...]:
    provider = event.provider_name

    match event:
        case events.ModelCallStarted():
            return ()
        case events.ModelCallCompleted():
            usage = event.usage
            model_line = (
                f"Model: {event.model_identifier} via {provider} | in "
                f"{usage.total_input_tokens} (cache read {usage.cache_read_input_tokens}, "
                f"write {usage.cache_creation_input_tokens}) | out {usage.output_tokens} | "
                f"{event.latency_seconds:.2f} s | stop {event.stop_reason}"
            )
            return (
                *_preview_line("Thought", event.thinking_preview),
                *_preview_line("Text", event.text_preview),
                TraceLine(model_line, full_only=True),
            )
        case events.ModelCallFailed():
            failed = (
                f"Model call failed: {event.model_identifier} via {provider} "
                f"({event.error_code}) after {event.latency_seconds:.2f} s"
            )
            return (TraceLine(failed),)
        case events.ModelCallRetried():
            retrying = (
                f"Retrying model call via {provider} (attempt {event.attempt}, "
                f"{event.error_code}) in {event.delay_seconds:.1f} s"
            )
            return (TraceLine(retrying),)
        case events.ModelRefusalFallbackUsed():
            category = "" if event.category is None else f" (category {event.category})"
            fallback = (
                f"Refusal fallback via {provider}: {event.original_model_identifier} -> "
                f"{event.fallback_model_identifier}{category}"
            )
            return (TraceLine(fallback),)


def _describe_tool_call(event: _ToolCallEvent) -> tuple[TraceLine, ...]:
    if isinstance(event, events.ToolCallStarted):
        invoking = f"Invoking: `{event.tool_name}`"
        return (TraceLine(invoking, event.arguments_preview, separator=" with `", closing="`"),)

    kind = "Tool result" if event.succeeded else "Tool error"
    milliseconds = round(event.duration_seconds * 1000)
    error_code = "" if event.succeeded or event.error_code is None else f", {event.error_code}"
    completed = f"{kind} `{event.tool_name}` ({milliseconds} ms{error_code})"

    return (TraceLine(completed, event.output_preview),)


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

    outcome = _outcome_text(event.succeeded, event.error_code)

    return (TraceLine(f"Delegation to {event.subagent_name}: {outcome}"),)


# ---- Helpers ----


def _preview_line(label: str, preview: str) -> tuple[TraceLine, ...]:
    """A full-only ``<label>: <preview>`` line, or nothing when the preview is empty."""
    if not preview:
        return ()

    return (TraceLine(label, preview, full_only=True),)


def _outcome_text(succeeded: bool, error_code: str | None) -> str:
    """``succeeded``, ``failed`` or ``failed (<error code>)``."""
    if succeeded:
        return "succeeded"

    return "failed" if error_code is None else f"failed ({error_code})"
