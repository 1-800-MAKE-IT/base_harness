"""Golden tests for the trace wording and ``format_trace_lines``.

Contract under test
-------------------
- At ``full`` verbosity each of the ten kept events gives its exact golden lines: run
  start (thread, run label and tags, prompts) with its ``Task:`` preview, run finish,
  output rejection and acceptance, the gate verdict with its prompt labels and
  feedback, no line for ``ModelCallStarted``, the ``Text:`` and ``Model:`` lines of a
  completed call, a failed call, and tool invocation and error. Previews are shown as
  they arrive (already truncated at emission). Every scope here is a root agent (depth
  1): boundaries are unindented, other lines are indented two spaces.
- ``summary`` hides the full-only lines and every preview, and indentation follows the
  agent depth: at depth 2 boundaries are indented two spaces and other lines four (and
  the run label and tags, shown on the root agent's line only, disappear). ``silent``
  gives no line for any event.

``format_trace_lines`` is internal, so it is imported from its module.
"""

import dataclasses

import pytest

from base_harness.observability import (
    AgentRunFinished,
    AgentRunStarted,
    EventScope,
    GateVerdictIssued,
    HarnessEvent,
    ModelCallCompleted,
    ModelCallFailed,
    ModelCallStarted,
    StructuredOutputAccepted,
    StructuredOutputRejected,
    ToolCallCompleted,
    ToolCallStarted,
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

THREAD = ThreadId("3f2a9c0d")
RUN = RunIdentifier("run-1")
ROOT = EventScope(THREAD, RUN, (AgentName("analyst"),))
SHORT_THREAD = EventScope(ThreadId("t-1"), RUN, (AgentName("analyst"),))
NESTED = EventScope(THREAD, RUN, (AgentName("supervisor"), AgentName("analyst")))

OPUS = ModelIdentifier("claude-opus-5-5")
QUERY = ToolName("sqlite_query")
AGENT_LABELS = ("analyst_system@v3#abcdef123456",)
RUN_USAGE = TokenUsage(input_tokens=300, output_tokens=1100, cache_read_input_tokens=4900)
CALL_USAGE = TokenUsage(
    input_tokens=300,
    output_tokens=340,
    cache_creation_five_minutes_input_tokens=50,
    cache_creation_one_hour_input_tokens=25,
    cache_read_input_tokens=900,
)

ENTERING = "> Entering agent analyst (gated_react) [thread 3f2a…]"
ROOT_RUN_PARTS = " label: nightly tags: sales, eu"
PROMPTS = " prompts: analyst_system@v3#abcdef123456"
FINISHED = "< Finished agent analyst: succeeded | 4 model calls | in 5200 / out 1100 | 12.4 s"
GATE = "Gate: REJECTED"
MODEL_LINE = (
    "Model: claude-opus-5-5 via anthropic | in 1275 (cache read 900, write 75) | out 340 | "
    "2.31 s | stop tool_use"
)
MODEL_FAILED = "Model call failed: claude-opus-5-5 via bedrock (model.rate_limited) after 0.50 s"
TOOL_ERROR = "Tool error `calculator` (1 ms)"

# (event at the root scope, golden lines at full verbosity)
# fmt: off
GOLDEN_CASES: list[tuple[HarnessEvent, tuple[str, ...]]] = [
    (
        AgentRunStarted(
            ROOT, 0.0, "gated_react", "Analyse the sales", AGENT_LABELS, None, "nightly",
            ("sales", "eu"),
        ),
        (ENTERING + ROOT_RUN_PARTS + PROMPTS, "  Task: Analyse the sales"),
    ),
    (
        AgentRunFinished(ROOT, 0.0, "succeeded", 4, RUN_USAGE, 12.44, None),
        (FINISHED,),
    ),
    (
        StructuredOutputRejected(ROOT, 0.0, "field.path: Field required"),
        ("  Output rejected: field.path: Field required",),
    ),
    (
        StructuredOutputAccepted(ROOT, 0.0, "AnalysisReport"),
        ("  Output accepted: AnalysisReport",),
    ),
    (
        GateVerdictIssued(ROOT, 0.0, False, "Cite the totals."),
        (f"  {GATE} - Cite the totals.",),
    ),
    (
        ModelCallStarted(ROOT, 0.0, OPUS, "anthropic"),
        (),
    ),
    (
        ModelCallCompleted(
            ROOT, 0.0, OPUS, "anthropic", CALL_USAGE, 0.0123, 2.314, "tool_use",
            "Let me query.", "req_1",
        ),
        ("  Text: Let me query.", f"  {MODEL_LINE}"),
    ),
    (
        ModelCallFailed(ROOT, 0.0, OPUS, "bedrock", "model.rate_limited", 0.5),
        (f"  {MODEL_FAILED}",),
    ),
    (
        ToolCallStarted(ROOT, 0.0, QUERY, ToolCallIdentifier("toolu_1"), '{"query": "SELECT 1"}'),
        ('  Invoking: `sqlite_query` with `{"query": "SELECT 1"}`',),
    ),
    (
        ToolCallCompleted(
            ROOT, 0.0, ToolName("calculator"), ToolCallIdentifier("toolu_2"), False, 0.001,
            "calculator failed: ZeroDivisionError",
        ),
        (f"  {TOOL_ERROR}: calculator failed: ZeroDivisionError",),
    ),
]

# The other wording of an event above.
VARIANT_CASES: list[tuple[HarnessEvent, tuple[str, ...]]] = [
    (
        AgentRunStarted(SHORT_THREAD, 0.0, "react", "", (), None, None, ()),
        ("> Entering agent analyst (react) [thread t-1]",),
    ),
    (
        AgentRunFinished(ROOT, 0.0, "failed", 1, TokenUsage.ZERO, 1.0, "agent.failed"),
        ("< Finished agent analyst: failed (agent.failed) | 1 model calls | in 0 / out 0 | 1.0 s",),
    ),
    (GateVerdictIssued(ROOT, 0.0, True, ""), ("  Gate: APPROVED",)),
    (
        ToolCallCompleted(ROOT, 0.0, QUERY, ToolCallIdentifier("toolu_3"), True, 0.02, "188"),
        ("  Tool result `sqlite_query` (20 ms): 188",),
    ),
]
# fmt: on


@pytest.mark.parametrize(("event", "golden_lines"), [*GOLDEN_CASES, *VARIANT_CASES])
def test_full_verbosity_gives_the_golden_lines(
    event: HarnessEvent, golden_lines: tuple[str, ...]
) -> None:
    assert format_trace_lines(event, verbosity=TraceVerbosity.FULL) == golden_lines


def test_summary_hides_full_only_lines_and_indents_by_agent_depth() -> None:
    summary_lines = [
        line
        for event, _ in GOLDEN_CASES
        for line in format_trace_lines(
            dataclasses.replace(event, scope=NESTED), verbosity=TraceVerbosity.SUMMARY
        )
    ]

    assert summary_lines == [
        "  " + ENTERING + PROMPTS,
        "  " + FINISHED,
        "    Output rejected",
        "    " + GATE,
        "    " + MODEL_FAILED,
        "    Invoking: `sqlite_query`",
        "    " + TOOL_ERROR,
    ]
    assert all(
        format_trace_lines(event, verbosity=TraceVerbosity.SILENT) == ()
        for event, _ in GOLDEN_CASES
    )
