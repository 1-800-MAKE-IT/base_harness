"""Unit test for ``TraceLoggingSink``.

Contract under test
-------------------
- ``handle(event)`` logs each line of ``format_trace_lines(event, verbosity=...)`` at
  INFO on the ``base_harness.trace`` logger, one record per line, in order.
- A record carries ``extra={TRACE_OUTCOME_ATTRIBUTE: outcome}`` when its event has an
  outcome (``warning`` for a gate rejection), and no such attribute otherwise.

The records are captured by pytest's real logging handler, on the real trace logger.
"""

import logging

import pytest

from base_harness.observability import (
    TRACE_LOGGER_NAME,
    TRACE_OUTCOME_ATTRIBUTE,
    EventScope,
    GateVerdictIssued,
    ToolCallStarted,
    TraceLoggingSink,
)
from base_harness.types import (
    AgentName,
    RunIdentifier,
    ThreadId,
    ToolCallIdentifier,
    ToolName,
    TraceVerbosity,
)

SCOPE = EventScope(ThreadId("t1"), RunIdentifier("r1"), (AgentName("analyst"),))


def test_lines_are_logged_at_info_with_their_outcome_attribute(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sink = TraceLoggingSink(TraceVerbosity.FULL)
    rejected = GateVerdictIssued(SCOPE, 0.0, False, "Cite the totals.", ())
    invoking = ToolCallStarted(SCOPE, 0.0, ToolName("calculator"), ToolCallIdentifier("t"), "")

    with caplog.at_level(logging.INFO, logger=TRACE_LOGGER_NAME):
        sink.handle(rejected)
        sink.handle(invoking)

    [rejected_record, invoking_record] = caplog.records
    assert [record.name for record in caplog.records] == [TRACE_LOGGER_NAME, TRACE_LOGGER_NAME]
    assert [record.levelno for record in caplog.records] == [logging.INFO, logging.INFO]
    assert rejected_record.getMessage() == "  Gate: REJECTED - Cite the totals."
    assert getattr(rejected_record, TRACE_OUTCOME_ATTRIBUTE) == "warning"
    assert invoking_record.getMessage() == "  Invoking: `calculator`"
    assert not hasattr(invoking_record, TRACE_OUTCOME_ATTRIBUTE)
