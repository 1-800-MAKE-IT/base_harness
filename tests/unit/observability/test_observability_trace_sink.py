"""Unit tests for ``TraceLoggingSink``.

Contract under test
-------------------
- ``handle`` logs every formatted line at INFO on the injected logger, one record per
  line, in order, using the verbosity fixed at construction.
- With ``use_colour`` the lines are green for successes, red for failures and yellow for
  gate rejections, and plain for other events; without it no ANSI code appears.
"""

import logging

import pytest

from base_harness.observability import (
    AgentRunFinished,
    EventScope,
    GateVerdictIssued,
    HarnessEvent,
    ModelCallCompleted,
    ModelCallFailed,
    ToolCallCompleted,
    ToolCallStarted,
    TraceLoggingSink,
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
    TraceVerbosity,
)

SCOPE = EventScope(
    ThreadId("t1"), RunIdentifier("r1"), (AgentName("analyst"),), (InvocationIdentifier("i1"),)
)
OPUS = ModelIdentifier("claude-opus-5-5")
CALCULATOR = ToolName("calculator")
TOOL_CALL = ToolCallIdentifier("toolu_1")
LOGGER_NAME = "tests.observability.trace"

GREEN, RED, YELLOW, RESET = "\x1b[32m", "\x1b[31m", "\x1b[33m", "\x1b[0m"


def captured_messages(
    caplog: pytest.LogCaptureFixture, sink: TraceLoggingSink, event: HarnessEvent
) -> list[str]:
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        sink.handle(event)

    assert all(record.levelno == logging.INFO for record in caplog.records)
    assert all(record.name == LOGGER_NAME for record in caplog.records)

    return [record.getMessage() for record in caplog.records]


def test_each_line_is_one_info_record_in_order(caplog: pytest.LogCaptureFixture) -> None:
    sink = TraceLoggingSink(logging.getLogger(LOGGER_NAME), TraceVerbosity.FULL, 400, False)
    completed = ModelCallCompleted(
        SCOPE, 0.0, OPUS, "anthropic", TokenUsage(1, 2), 0.5, "end_turn", "Done.", "Think.",
        (), (), None,
    )  # fmt: skip

    messages = captured_messages(caplog, sink, completed)

    assert messages == [
        "  Thought: Think.",
        "  Text: Done.",
        "  Model: claude-opus-5-5 via anthropic | in 1 (cache read 0, write 0) | out 2 | "
        "0.50 s | stop end_turn",
    ]


def test_verbosity_is_fixed_at_construction(caplog: pytest.LogCaptureFixture) -> None:
    sink = TraceLoggingSink(logging.getLogger(LOGGER_NAME), TraceVerbosity.SILENT, 400, False)

    assert (
        captured_messages(caplog, sink, ToolCallStarted(SCOPE, 0.0, CALCULATOR, TOOL_CALL, ""))
        == []
    )


@pytest.mark.parametrize(
    ("event", "colour"),
    [
        (AgentRunFinished(SCOPE, 0.0, 1, 0, TokenUsage(), 1.0, "succeeded", None), GREEN),
        (AgentRunFinished(SCOPE, 0.0, 1, 0, TokenUsage(), 1.0, "failed", "x.y"), RED),
        (ToolCallCompleted(SCOPE, 0.0, CALCULATOR, TOOL_CALL, True, None, 0.0, ""), GREEN),
        (ToolCallCompleted(SCOPE, 0.0, CALCULATOR, TOOL_CALL, False, "x.y", 0.0, ""), RED),
        (ModelCallFailed(SCOPE, 0.0, OPUS, "anthropic", "model.overloaded", 0.1), RED),
        (GateVerdictIssued(SCOPE, 0.0, True, ""), GREEN),
        (GateVerdictIssued(SCOPE, 0.0, False, "Fix it."), YELLOW),
        (ToolCallStarted(SCOPE, 0.0, CALCULATOR, TOOL_CALL, ""), ""),
    ],
)
def test_colours_only_when_enabled(
    caplog: pytest.LogCaptureFixture, event: HarnessEvent, colour: str
) -> None:
    logger = logging.getLogger(LOGGER_NAME)
    coloured_sink = TraceLoggingSink(logger, TraceVerbosity.FULL, 400, True)
    plain_sink = TraceLoggingSink(logger, TraceVerbosity.FULL, 400, False)

    [plain_line] = captured_messages(caplog, plain_sink, event)
    caplog.clear()
    [coloured_line] = captured_messages(caplog, coloured_sink, event)

    assert "\x1b" not in plain_line
    expected = f"{colour}{plain_line}{RESET}" if colour else plain_line
    assert coloured_line == expected
