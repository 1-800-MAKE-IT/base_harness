"""Pure formatting of events into LangChain-style, human-readable trace lines.

Contract
--------
Public names (internal to ``observability``; ``trace_sink.py`` is the user):
- ``format_trace_lines(event, *, verbosity: TraceVerbosity) -> tuple[str, ...]``: the
  trace lines for one event (possibly none). The wording of each line is defined in
  ``trace_wording.py``; this function applies the verbosity and the indentation.

Verbosity:
- ``silent``: no lines for any event.
- ``summary``: every line that is not full-only, without previews. Every failure is
  visible here.
- ``full``: every line; a line with a non-empty preview shows it as is
  (``text + separator + preview + closing``). Previews were truncated once, at
  emission (``EventDispatcher.preview``), so they are never shortened here.

Layout: indentation is two spaces per level of ``max(len(scope.agent_path) - 1, 0)``.
Agent boundaries (``> Entering agent ...``, ``< Finished agent ...``) start at that
indentation; every other line is indented two spaces more, so a subagent's lines nest
inside its supervisor's.

This module does NOT log or colour lines (``trace_sink.py`` does), raises nothing and
has no state.
"""

from base_harness.observability.events import HarnessEvent
from base_harness.observability.trace_wording import TraceLine, describe_event
from base_harness.types import TraceVerbosity

_INDENT = "  "


def format_trace_lines(event: HarnessEvent, *, verbosity: TraceVerbosity) -> tuple[str, ...]:
    """Return the trace lines for ``event`` at ``verbosity`` (empty when nothing shows)."""
    if verbosity is TraceVerbosity.SILENT:
        return ()

    full = verbosity is TraceVerbosity.FULL
    scope_indentation = _INDENT * max(len(event.scope.agent_path) - 1, 0)

    rendered_lines: list[str] = []

    for line in describe_event(event):
        if line.full_only and not full:
            continue

        indentation = scope_indentation if line.boundary else scope_indentation + _INDENT
        text = _text_with_preview(line) if full else line.text

        rendered_lines.append(indentation + text)

    return tuple(rendered_lines)


def _text_with_preview(line: TraceLine) -> str:
    """The line's text plus its preview, when it has one."""
    if not line.preview:
        return line.text

    return line.text + line.separator + line.preview + line.closing
