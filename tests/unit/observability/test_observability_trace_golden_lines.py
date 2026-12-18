"""Golden tests for ``format_trace_lines``: every event type at every verbosity.

Contract under test
-------------------
- ``summary`` shows run start (with prompt version labels) and finish, tool names with
  results or errors (with the error code), failed model calls, retries, rejected and
  missing outputs, fallbacks, verdicts and delegation start and finish; no previews.
- ``full`` adds the previews (task, thinking, text, arguments, output, feedback), the
  ``Model:`` line naming the provider and accepted outputs.
- ``silent`` gives no lines for any event; ``ModelCallStarted`` never gives a line.
- Every scope here is a root agent (depth 1): boundaries are unindented, other lines
  are indented two spaces (``test_observability_trace_layout.py`` covers nesting).
"""

import pytest

from base_harness.observability import (
    AgentRunFinished,
    AgentRunStarted,
    EventScope,
    GateVerdictIssued,
    HarnessEvent,
    ModelCallCompleted,
    ModelCallFailed,
    ModelCallRetried,
    ModelCallStarted,
    ModelRefusalFallbackUsed,
    StructuredOutputAccepted,
    StructuredOutputMissing,
    StructuredOutputRejected,
    SubagentDelegationFinished,
    SubagentDelegationStarted,
    ToolCallCompleted,
    ToolCallStarted,
    format_trace_lines,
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

ROOT = EventScope(
    thread_id=ThreadId("3f2a9c0d"),
    run_identifier=RunIdentifier("run-1"),
    agent_path=(AgentName("analyst"),),
    invocation_path=(InvocationIdentifier("invocation-1"),),
)
OPUS = ModelIdentifier("claude-opus-5-5")
LABELS = ("analyst_system@v3#abcdef123456",)
QUERY = ToolName("sqlite_query")
RUN_USAGE = TokenUsage(input_tokens=300, output_tokens=1100, cache_read_input_tokens=4900)
FAILED_RUN_USAGE = TokenUsage(input_tokens=10, output_tokens=5)
CALL_USAGE = TokenUsage(input_tokens=300, output_tokens=340, cache_read_input_tokens=900)

ENTERING = (
    "> Entering agent analyst (gated_react) [thread 3f2a…] label: nightly tags: sales, eu "
    "prompts: analyst_system@v3#abcdef123456"
)
FINISHED = (
    "< Finished agent analyst: succeeded | 4 model calls | 6 tool calls | in 5200 / out 1100 "
    "| 12.4 s"
)
FINISHED_FAILED = (
    "< Finished agent analyst: failed (model.refused) | 1 model calls | 0 tool calls | in 10 / "
    "out 5 | 0.2 s"
)
MODEL_LINE = (
    "  Model: claude-opus-5-5 via anthropic | in 1200 (cache read 900, write 0) | out 340 | "
    "2.31 s | stop tool_use"
)
FALLBACK = "  Refusal fallback via anthropic: claude-opus-5-5 -> claude-sonnet-5-5 (category cyber)"
TOOL_ERROR = "  Tool error `calculator` (1 ms, tool.execution_failed)"
MODEL_FAILED = "  Model call failed: claude-opus-5-5 via bedrock (model.rate_limited) after 0.50 s"
DELEGATION_FAILED = "  Delegation to fact_checker: failed (agent.iteration_limit_exceeded)"

# (event, summary lines, full lines)
# fmt: off
GOLDEN_CASES: list[tuple[HarnessEvent, tuple[str, ...], tuple[str, ...]]] = [
    (
        AgentRunStarted(
            ROOT, 0.0, "gated_react", "Analyse  the\nsales", LABELS, "nightly", ("sales", "eu")
        ),
        (ENTERING,),
        (ENTERING, "  Task: Analyse the sales"),
    ),
    (
        AgentRunFinished(ROOT, 0.0, 4, 6, RUN_USAGE, 12.44, "succeeded", None),
        (FINISHED,),
        (FINISHED,),
    ),
    (
        AgentRunFinished(ROOT, 0.0, 1, 0, FAILED_RUN_USAGE, 0.25, "failed", "model.refused"),
        (FINISHED_FAILED,),
        (FINISHED_FAILED,),
    ),
    (ModelCallStarted(ROOT, 0.0, OPUS, "anthropic", 3, LABELS), (), ()),
    (
        ModelCallCompleted(
            ROOT, 0.0, OPUS, "anthropic", CALL_USAGE, 2.314, "tool_use",
            "Let me query.", "Need the totals.", (QUERY,), LABELS, "req_1",
        ),
        (),
        ("  Thought: Need the totals.", "  Text: Let me query.", MODEL_LINE),
    ),
    (
        ModelCallFailed(ROOT, 0.0, OPUS, "bedrock", "model.rate_limited", 0.5),
        (MODEL_FAILED,),
        (MODEL_FAILED,),
    ),
    (
        ModelCallRetried(ROOT, 0.0, OPUS, "bedrock", 1, "model.rate_limited", 1.2),
        ("  Retrying model call via bedrock (attempt 1, model.rate_limited) in 1.2 s",),
        ("  Retrying model call via bedrock (attempt 1, model.rate_limited) in 1.2 s",),
    ),
    (
        ModelRefusalFallbackUsed(
            ROOT, 0.0, OPUS, ModelIdentifier("claude-sonnet-5-5"), "anthropic", "cyber"
        ),
        (FALLBACK,),
        (FALLBACK,),
    ),
    (
        ToolCallStarted(ROOT, 0.0, QUERY, ToolCallIdentifier("toolu_1"), '{"query": "SELECT 1"}'),
        ("  Invoking: `sqlite_query`",),
        ('  Invoking: `sqlite_query` with `{"query": "SELECT 1"}`',),
    ),
    (
        ToolCallCompleted(
            ROOT, 0.0, QUERY, ToolCallIdentifier("toolu_1"), True, None, 0.012, '{"columns": []}'
        ),
        ("  Tool result `sqlite_query` (12 ms)",),
        ('  Tool result `sqlite_query` (12 ms): {"columns": []}',),
    ),
    (
        ToolCallCompleted(
            ROOT, 0.0, ToolName("calculator"), ToolCallIdentifier("toolu_2"), False,
            "tool.execution_failed", 0.001, "calculator failed: ZeroDivisionError",
        ),
        (TOOL_ERROR,),
        (TOOL_ERROR + ": calculator failed: ZeroDivisionError",),
    ),
    (
        StructuredOutputRejected(ROOT, 0.0, 1, "field.path: Field required"),
        ("  Output rejected (attempt 1)",),
        ("  Output rejected (attempt 1): field.path: Field required",),
    ),
    (
        StructuredOutputMissing(ROOT, 0.0, 2),
        ("  Output missing (attempt 2)",),
        ("  Output missing (attempt 2)",),
    ),
    (
        StructuredOutputAccepted(ROOT, 0.0, "AnalysisReport"),
        (),
        ("  Output accepted: AnalysisReport",),
    ),
    (
        GateVerdictIssued(ROOT, 0.0, False, "Cite the totals."),
        ("  Gate: REJECTED",),
        ("  Gate: REJECTED - Cite the totals.",),
    ),
    (GateVerdictIssued(ROOT, 0.0, True, ""), ("  Gate: APPROVED",), ("  Gate: APPROVED",)),
    (
        SubagentDelegationStarted(ROOT, 0.0, AgentName("fact_checker"), "Check the totals"),
        ("  Delegating to fact_checker",),
        ("  Delegating to fact_checker: Check the totals",),
    ),
    (
        SubagentDelegationFinished(
            ROOT, 0.0, AgentName("fact_checker"), False, "agent.iteration_limit_exceeded"
        ),
        (DELEGATION_FAILED,),
        (DELEGATION_FAILED,),
    ),
]
# fmt: on

CASE_IDENTIFIERS = [f"{index}-{type(case[0]).__name__}" for index, case in enumerate(GOLDEN_CASES)]


def lines_at(event: HarnessEvent, verbosity: TraceVerbosity) -> tuple[str, ...]:
    return format_trace_lines(event, verbosity=verbosity, max_preview_characters=400)


@pytest.mark.parametrize(("event", "summary", "full"), GOLDEN_CASES, ids=CASE_IDENTIFIERS)
def test_lines_at_each_verbosity(
    event: HarnessEvent, summary: tuple[str, ...], full: tuple[str, ...]
) -> None:
    assert lines_at(event, TraceVerbosity.SILENT) == ()
    assert lines_at(event, TraceVerbosity.SUMMARY) == summary
    assert lines_at(event, TraceVerbosity.FULL) == full
