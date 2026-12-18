"""The wording of model-call and tool-call trace lines.

Contract
--------
Public names (internal to ``observability``; ``trace_line_descriptions.py`` is the user):
- ``ModelCallEvent`` and ``ToolCallEvent``: runtime unions (usable with ``isinstance``)
  of the model-call and tool-call events.
- ``describe_model_call(event) -> tuple[TraceLine, ...]``: ``ModelCallStarted`` has no
  line; ``ModelCallCompleted`` gives the full-only ``Thought:`` and ``Text:`` previews
  and the full-only ``Model:`` line (``in`` = total input tokens, cache reads and writes
  included; ``write`` = cache writes of both lifetimes); failed calls, retries and
  refusal fallbacks always show.
- ``describe_tool_call(event) -> tuple[TraceLine, ...]``: ``Invoking`` (arguments as the
  preview) and ``Tool result`` / ``Tool error`` with the duration in milliseconds; a
  tool error shows its error code at every verbosity.

Every line is worded as in the trace format of ``docs/contracts/runtime.md``.

This module does NOT apply verbosity, shorten previews or indent (``trace_formatting``
does) and raises nothing.
"""

from base_harness.observability import events
from base_harness.observability.trace_line import TraceLine, preview_line

ModelCallEvent = (
    events.ModelCallStarted
    | events.ModelCallCompleted
    | events.ModelCallFailed
    | events.ModelCallRetried
    | events.ModelRefusalFallbackUsed
)
ToolCallEvent = events.ToolCallStarted | events.ToolCallCompleted


def describe_model_call(event: ModelCallEvent) -> tuple[TraceLine, ...]:
    """Return the lines of one model-call event."""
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
                *preview_line("Thought", event.thinking_preview),
                *preview_line("Text", event.text_preview),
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


def describe_tool_call(event: ToolCallEvent) -> tuple[TraceLine, ...]:
    """Return the line of one tool-call event."""
    if isinstance(event, events.ToolCallStarted):
        invoking = f"Invoking: `{event.tool_name}`"
        return (TraceLine(invoking, event.arguments_preview, separator=" with `", closing="`"),)

    kind = "Tool result" if event.succeeded else "Tool error"
    milliseconds = round(event.duration_seconds * 1000)
    error_code = "" if event.succeeded or event.error_code is None else f", {event.error_code}"
    completed = f"{kind} `{event.tool_name}` ({milliseconds} ms{error_code})"

    return (TraceLine(completed, event.output_preview),)
