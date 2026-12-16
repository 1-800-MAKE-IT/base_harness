"""Unit tests for the layout rules of ``format_trace_lines``: indentation and shortening.

Contract under test
-------------------
- Indentation is two spaces per level of ``max(len(scope.agent_path) - 1, 0)``; agent
  boundaries start at that indentation and every other line two spaces deeper.
- The thread id shows only its first four characters plus ``"…"`` when longer; a
  boundary without a thread id, run label, run tags or prompt labels omits those parts.
- The run label and tags show on the root agent's line only (depth 0 or 1).
- At full verbosity every preview is shortened to ``max_preview_characters``, and a
  preview's closing backtick survives the shortening.
"""

import pytest

from base_harness.observability import (
    AgentRunStarted,
    EventScope,
    ToolCallCompleted,
    ToolCallStarted,
    format_trace_lines,
)
from base_harness.types import (
    AgentName,
    InvocationIdentifier,
    RunIdentifier,
    ThreadId,
    ToolCallIdentifier,
    ToolName,
    TraceVerbosity,
)

AGENT_NAMES = ("supervisor", "analyst", "fact_checker")


def scope_at_depth(depth: int, thread_id: str | None = "t1") -> EventScope:
    names = AGENT_NAMES[:depth]

    return EventScope(
        thread_id=None if thread_id is None else ThreadId(thread_id),
        run_identifier=RunIdentifier("run-1"),
        agent_path=tuple(AgentName(name) for name in names),
        invocation_path=tuple(InvocationIdentifier(f"invocation-{name}") for name in names),
    )


def tool_started(scope: EventScope, arguments_preview: str = "") -> ToolCallStarted:
    return ToolCallStarted(
        scope, 0.0, ToolName("calculator"), ToolCallIdentifier("toolu_1"), arguments_preview
    )


@pytest.mark.parametrize(
    ("depth", "boundary_indentation"),
    [(0, ""), (1, ""), (2, "  "), (3, "    ")],
)
def test_lines_nest_by_agent_depth(depth: int, boundary_indentation: str) -> None:
    scope = scope_at_depth(depth)
    entering = AgentRunStarted(scope, 0.0, "react", "", (), "nightly", ("sales",))

    [boundary] = format_trace_lines(
        entering, verbosity=TraceVerbosity.SUMMARY, max_preview_characters=50
    )
    [body] = format_trace_lines(
        tool_started(scope), verbosity=TraceVerbosity.SUMMARY, max_preview_characters=50
    )

    agent_name = AGENT_NAMES[depth - 1] if depth else "(unscoped)"
    run_parts = " label: nightly tags: sales" if depth <= 1 else ""
    assert boundary == (
        f"{boundary_indentation}> Entering agent {agent_name} (react) [thread t1]{run_parts}"
    )
    assert body == f"{boundary_indentation}  Invoking: `calculator`"


@pytest.mark.parametrize(
    ("thread_id", "expected"),
    [
        ("3f2a9c0d", "> Entering agent supervisor (react) [thread 3f2a…]"),
        ("3f2a", "> Entering agent supervisor (react) [thread 3f2a]"),
        (None, "> Entering agent supervisor (react)"),
    ],
)
def test_thread_id_is_shortened_or_omitted(thread_id: str | None, expected: str) -> None:
    entering = AgentRunStarted(scope_at_depth(1, thread_id), 0.0, "react", "", (), None, ())

    lines = format_trace_lines(entering, verbosity=TraceVerbosity.FULL, max_preview_characters=50)

    assert lines == (expected,)


def test_full_previews_are_shortened_to_the_limit() -> None:
    scope = scope_at_depth(1)
    completed = ToolCallCompleted(
        scope, 0.0, ToolName("calculator"), ToolCallIdentifier("toolu_1"), True, None, 0.0,
        "0123456789 overflow",
    )  # fmt: skip

    [result] = format_trace_lines(
        completed, verbosity=TraceVerbosity.FULL, max_preview_characters=8
    )
    [invoking] = format_trace_lines(
        tool_started(scope, '{"expression": "1 / 0"}'),
        verbosity=TraceVerbosity.FULL,
        max_preview_characters=8,
    )

    assert result == "  Tool result `calculator` (0 ms): 0123456…"
    assert invoking == '  Invoking: `calculator` with `{"expre…`'
