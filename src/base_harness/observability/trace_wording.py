"""The wording of each event's trace lines, before verbosity and indentation are applied.

Contract
--------
Public names (internal to ``observability``; ``trace_formatting.py`` is the user):
- ``TraceLine``: one line before verbosity and indentation: ``text`` (always shown);
  ``separator + preview + closing`` (appended at full verbosity when ``preview`` is not
  empty); ``full_only`` (shown only at full verbosity); ``boundary`` (an agent
  boundary, not indented as a body line).
- ``preview_line(label, preview) -> tuple[TraceLine, ...]``: a full-only
  ``<label>: <preview>`` line, or nothing when ``preview`` is empty.
- ``outcome_text(succeeded, error_code) -> str``: ``succeeded``, ``failed`` or
  ``failed (<error code>)``.
- ``describe_event(event) -> tuple[TraceLine, ...]``: the lines of one event:
  - ``> Entering agent <name> (<kind>) [thread 3f2a…]`` (four characters of the thread),
    then, on the root agent's line only (an agent path of at most one entry), the run's
    ``label: <run label>`` and ``tags: <tags>``, then ``prompts: <labels>``; each part
    only when present. Its ``Task:`` preview is full-only.
  - ``< Finished agent`` gives the outcome, the model call count, the total input and
    output tokens and the duration.
  - ``ModelCallStarted`` has no line. ``ModelCallCompleted`` gives the full-only
    ``Text:`` preview and the full-only ``Model:`` line (``in`` = total input tokens,
    cache reads and writes included; ``write`` = cache writes of both lifetimes); a
    failed model call always shows.
  - ``Invoking`` (arguments as the preview), then ``Tool result`` or ``Tool error`` with
    the duration in milliseconds; a tool error shows its error code at every verbosity.
  - ``Output rejected`` (feedback as the preview); ``Output accepted`` is full-only;
    ``Gate: APPROVED`` or ``Gate: REJECTED``, with ``prompts: <labels>`` when present
    and the feedback as the preview.

Previews arrive already truncated (``EventDispatcher.preview``); this module never
shortens them. It does NOT apply verbosity or indentation (``trace_formatting`` does)
and raises nothing.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from base_harness.observability import events

_THREAD_PREVIEW_CHARACTERS = 4

# ---- Trace line ----


@dataclass(frozen=True, slots=True)
class TraceLine:
    """One trace line before verbosity and indentation."""

    text: str
    preview: str = ""
    separator: str = ": "
    closing: str = ""
    full_only: bool = False
    boundary: bool = False


def preview_line(label: str, preview: str) -> tuple[TraceLine, ...]:
    """A full-only ``<label>: <preview>`` line, or nothing when the preview is empty."""
    if not preview:
        return ()

    return (TraceLine(label, preview, full_only=True),)


def outcome_text(succeeded: bool, error_code: str | None) -> str:
    """``succeeded``, ``failed`` or ``failed (<error code>)``."""
    if succeeded:
        return "succeeded"

    return "failed" if error_code is None else f"failed ({error_code})"


# ---- Dispatch by area ----

# Runtime unions (usable with isinstance) that group the events by area.
_AgentRunEvent = events.AgentRunStarted | events.AgentRunFinished
_ModelCallEvent = events.ModelCallStarted | events.ModelCallCompleted | events.ModelCallFailed
_ToolCallEvent = events.ToolCallStarted | events.ToolCallCompleted
_OutputEvent = (
    events.StructuredOutputRejected | events.StructuredOutputAccepted | events.GateVerdictIssued
)


def describe_event(event: events.HarnessEvent) -> tuple[TraceLine, ...]:
    """Return the lines that describe ``event`` (see the module contract)."""
    if isinstance(event, _AgentRunEvent):
        return _describe_agent_run(event)

    if isinstance(event, _ModelCallEvent):
        return _describe_model_call(event)

    if isinstance(event, _ToolCallEvent):
        return _describe_tool_call(event)

    return _describe_output(event)


# ---- Agent runs ----


def _describe_agent_run(event: _AgentRunEvent) -> tuple[TraceLine, ...]:
    agent_path = event.scope.agent_path
    agent_name = agent_path[-1] if agent_path else "(unscoped)"

    if isinstance(event, events.AgentRunFinished):
        outcome = outcome_text(event.outcome == "succeeded", event.error_code)
        usage = event.usage
        finished = (
            f"< Finished agent {agent_name}: {outcome} | {event.model_call_count} model "
            f"calls | in {usage.total_input_tokens} / out {usage.output_tokens} | "
            f"{event.duration_seconds:.1f} s"
        )
        return (TraceLine(finished, boundary=True),)

    entering = _entering_text(event, agent_name)

    return (TraceLine(entering, boundary=True), *preview_line("Task", event.task_preview))


def _entering_text(event: events.AgentRunStarted, agent_name: str) -> str:
    """The ``> Entering agent ...`` text (see the module contract)."""
    thread_id = event.scope.thread_id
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


# ---- Model and tool calls ----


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
                *preview_line("Text", event.text_preview),
                TraceLine(model_line, full_only=True),
            )
        case events.ModelCallFailed():
            failed = (
                f"Model call failed: {event.model_identifier} via {provider} "
                f"({event.error_code}) after {event.latency_seconds:.2f} s"
            )
            return (TraceLine(failed),)


def _describe_tool_call(event: _ToolCallEvent) -> tuple[TraceLine, ...]:
    if isinstance(event, events.ToolCallStarted):
        invoking = f"Invoking: `{event.tool_name}`"
        return (TraceLine(invoking, event.arguments_preview, separator=" with `", closing="`"),)

    kind = "Tool result" if event.succeeded else "Tool error"
    milliseconds = round(event.duration_seconds * 1000)
    error_code = "" if event.succeeded or event.error_code is None else f", {event.error_code}"
    completed = f"{kind} `{event.tool_name}` ({milliseconds} ms{error_code})"

    return (TraceLine(completed, event.output_preview),)


# ---- Outputs and gate verdicts ----


def _describe_output(event: _OutputEvent) -> tuple[TraceLine, ...]:
    match event:
        case events.StructuredOutputRejected():
            return (TraceLine("Output rejected", event.feedback_preview),)
        case events.StructuredOutputAccepted():
            return (TraceLine(f"Output accepted: {event.output_model_name}", full_only=True),)
        case events.GateVerdictIssued():
            verdict = "APPROVED" if event.approved else "REJECTED"
            gate = f"Gate: {verdict}{_listed('prompts', event.prompt_version_labels)}"
            return (TraceLine(gate, event.feedback_preview, separator=" - "),)
