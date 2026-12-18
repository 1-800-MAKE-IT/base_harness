"""Unit tests for ``TraceLoggingSink``.

Contract under test
-------------------
- ``handle`` logs every formatted line at INFO on the injected logger, one record per
  line, in order, using the verbosity fixed at construction.
- Each record carries the event's ``trace_outcome`` (``success``, ``failure`` or
  ``warning`` for gate rejections; none for neutral events) and never an ANSI code.
"""

import logging

import pytest

from base_harness.observability import (
    TRACE_OUTCOME_ATTRIBUTE,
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


def captured_messages(
    caplog: pytest.LogCaptureFixture, sink: TraceLoggingSink, event: HarnessEvent
) -> list[str]:
    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        sink.handle(event)

    assert all(record.levelno == logging.INFO for record in caplog.records)
    assert all(record.name == LOGGER_NAME for record in caplog.records)

    return [record.getMessage() for record in caplog.records]


def test_each_line_is_one_info_record_in_order(caplog: pytest.LogCaptureFixture) -> None:
    sink = TraceLoggingSink(logging.getLogger(LOGGER_NAME), TraceVerbosity.FULL, 400)
    completed = ModelCallCompleted(
        SCOPE, 0.0, OPUS, "anthropic", TokenUsage(input_tokens=1, output_tokens=2), 0.5,
        "end_turn", "Done.", "Think.", (), (), None,
    )  # fmt: skip

    messages = captured_messages(caplog, sink, completed)

    assert messages == [
        "  Thought: Think.",
        "  Text: Done.",
        "  Model: claude-opus-5-5 via anthropic | in 1 (cache read 0, write 0) | out 2 | "
        "0.50 s | stop end_turn",
    ]


def test_verbosity_is_fixed_at_construction(caplog: pytest.LogCaptureFixture) -> None:
    sink = TraceLoggingSink(logging.getLogger(LOGGER_NAME), TraceVerbosity.SILENT, 400)

    assert (
        captured_messages(caplog, sink, ToolCallStarted(SCOPE, 0.0, CALCULATOR, TOOL_CALL, ""))
        == []
    )


@pytest.mark.parametrize(
    ("event", "trace_outcome"),
    [
        (AgentRunFinished(SCOPE, 0.0, 1, 0, TokenUsage(), 1.0, "succeeded", None), "success"),
        (AgentRunFinished(SCOPE, 0.0, 1, 0, TokenUsage(), 1.0, "failed", "x.y"), "failure"),
        (ToolCallCompleted(SCOPE, 0.0, CALCULATOR, TOOL_CALL, True, None, 0.0, ""), "success"),
        (ToolCallCompleted(SCOPE, 0.0, CALCULATOR, TOOL_CALL, False, "x.y", 0.0, ""), "failure"),
        (ModelCallFailed(SCOPE, 0.0, OPUS, "anthropic", "model.overloaded", 0.1), "failure"),
        (GateVerdictIssued(SCOPE, 0.0, True, ""), "success"),
        (GateVerdictIssued(SCOPE, 0.0, False, "Fix it."), "warning"),
        (ToolCallStarted(SCOPE, 0.0, CALCULATOR, TOOL_CALL, ""), None),
    ],
)
def test_records_carry_the_outcome_and_no_ansi_codes(
    caplog: pytest.LogCaptureFixture, event: HarnessEvent, trace_outcome: str | None
) -> None:
    sink = TraceLoggingSink(logging.getLogger(LOGGER_NAME), TraceVerbosity.FULL, 400)

    with caplog.at_level(logging.INFO, logger=LOGGER_NAME):
        sink.handle(event)

    [trace_record] = caplog.records
    assert getattr(trace_record, TRACE_OUTCOME_ATTRIBUTE, None) == trace_outcome
    assert "\x1b" not in trace_record.getMessage()
