"""Pure formatting of events into LangChain-style, human-readable trace lines.

Contract
--------
Public names:
- ``format_trace_lines(event, *, verbosity: TraceVerbosity, max_preview_characters: int)
  -> tuple[str, ...]``: the trace lines for one event (possibly none). The wording of
  each line is defined in ``trace_line_descriptions.py``; this function applies the
  verbosity, the preview length and the indentation.

Verbosity:
- ``silent``: no lines for any event.
- ``summary``: agent (and so run) start, with prompt version labels, and finish; tool
  calls with results or errors and durations; failed model calls and model-call
  retries; structured-output rejections and missing calls; refusal fallbacks; gate
  verdicts; delegation start and finish. No previews. Every failure is visible here.
- ``full``: everything in ``summary``, plus previews (task, thinking, text, arguments,
  output, feedback) shortened to ``max_preview_characters`` with ``preview_text``, the
  ``Model:`` line of every completed call and accepted outputs. ``ModelCallStarted``
  never produces a line.

Layout: indentation is two spaces per level of ``max(len(scope.agent_path) - 1, 0)``.
Agent boundaries (``> Entering agent ...``, ``< Finished agent ...``) start at that
indentation; every other line is indented two spaces more, so a subagent's lines nest
inside its supervisor's:

    > Entering agent analyst (gated_react) [thread 3f2a…] prompts: analyst_system@v3#…
      Invoking: `sqlite_query` with `{"query": "SELECT ..."}`
      > Entering agent fact_checker (react) [thread 3f2a…]

Errors: ``ConfigurationError`` (from ``preview_text``) when ``max_preview_characters`` is
below 1 and a preview is shown.

This module does NOT log or colour lines (``trace_sink.py`` does) and has no state.
"""

from base_harness.observability.events import HarnessEvent
from base_harness.observability.text_preview import preview_text
from base_harness.observability.trace_line import TraceLine
from base_harness.observability.trace_line_descriptions import describe_event
from base_harness.types import TraceVerbosity

_INDENT = "  "


def format_trace_lines(
    event: HarnessEvent,
    *,
    verbosity: TraceVerbosity,
    max_preview_characters: int,
) -> tuple[str, ...]:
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
        text = _text_with_preview(line, max_preview_characters) if full else line.text

        rendered_lines.append(indentation + text)

    return tuple(rendered_lines)


def _text_with_preview(line: TraceLine, max_preview_characters: int) -> str:
    """The line's text plus its shortened preview, when it has one."""
    if not line.preview:
        return line.text

    shortened_preview = preview_text(line.preview, max_preview_characters)

    return line.text + line.separator + shortened_preview + line.closing
