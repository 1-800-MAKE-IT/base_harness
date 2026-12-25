"""Unit test for ``TraceLoggingSink``.

Contract under test
-------------------
- ``handle(event)`` logs each line of ``format_trace_lines(event, verbosity=...)`` at
  INFO on the ``base_harness.trace`` logger, one record per line, in order.
- A record carries ``extra={TRACE_OUTCOME_ATTRIBUTE: outcome}`` when its event has an
  outcome, and no such attribute otherwise.

The records are captured by pytest's real logging handler, on the real trace logger.
"""

import logging

import pytest

from base_harness.observability import (
    TRACE_LOGGER_NAME,
    TRACE_OUTCOME_ATTRIBUTE,
    AgentRunFinished,
    AgentRunStarted,
    EventScope,
    GateVerdictIssued,
    HarnessEvent,
    ModelCallFailed,
    StructuredOutputAccepted,
    ToolCallCompleted,
    TraceLoggingSink,
)
from base_harness.observability.trace_formatting import format_trace_lines
from base_harness.types import (
    AgentName,
    ModelIdentifier,
    RunIdentifier,
    ThreadId,
    TokenUsage,
    ToolCallIdentifier,
    ToolName,
    TraceVerbosity,
)

SCOPE = EventScope(ThreadId("t1"), RunIdentifier("r1"), (AgentName("analyst"),))
MODEL = ModelIdentifier("claude-opus-5-5")
TOOL = ToolName("calculator")
CALL = ToolCallIdentifier("toolu_1")

# One event per outcome rule; None is a neutral line without the attribute.
# fmt: off
OUTCOME_CASES: list[tuple[HarnessEvent, str | None]] = [
    (AgentRunFinished(SCOPE, 0.0, "succeeded", 1, TokenUsage.ZERO, 1.0, None), "success"),
    (AgentRunFinished(SCOPE, 0.0, "failed", 1, TokenUsage.ZERO, 1.0, None), "failure"),
    (ToolCallCompleted(SCOPE, 0.0, TOOL, CALL, True, 0.1, "3"), "success"),
    (ToolCallCompleted(SCOPE, 0.0, TOOL, CALL, False, 0.1, "Failed."), "failure"),
    (GateVerdictIssued(SCOPE, 0.0, True, ""), "success"),
    (GateVerdictIssued(SCOPE, 0.0, False, "Cite the totals."), "warning"),
    (StructuredOutputAccepted(SCOPE, 0.0, "Answer"), "success"),
    (ModelCallFailed(SCOPE, 0.0, MODEL, "anthropic", "model.overloaded", 0.5), "failure"),
    (AgentRunStarted(SCOPE, 0.0, "react", "Count.", (), None, None, ()), None),
]
# fmt: on


@pytest.mark.parametrize("verbosity", [TraceVerbosity.SUMMARY, TraceVerbosity.FULL])
@pytest.mark.parametrize(("event", "outcome"), OUTCOME_CASES)
def test_each_line_is_one_info_record_with_the_outcome(
    event: HarnessEvent,
    outcome: str | None,
    verbosity: TraceVerbosity,
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger=TRACE_LOGGER_NAME):
        TraceLoggingSink(verbosity).handle(event)

    expected_lines = format_trace_lines(event, verbosity=verbosity)
    assert [record.getMessage() for record in caplog.records] == list(expected_lines)

    for record in caplog.records:
        assert (record.name, record.levelno) == (TRACE_LOGGER_NAME, logging.INFO)
        assert getattr(record, TRACE_OUTCOME_ATTRIBUTE, None) == outcome
