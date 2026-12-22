"""The tool executor: runs one assistant message's tool calls and returns their results.

Contract
--------
Public name:
- ``execute_tool_calls(calls, tools, *, config, events, scope) ->
  list[ToolResultBlockParam]``: runs the calls sequentially, in call order (L11; no
  timeouts). For each call:
  1. it emits ``ToolCallStarted`` with ``arguments_preview=events.preview(arguments)``;
  2. an unknown tool name gives the outcome ``"Unknown tool '<name>'. Available tools:
     <sorted names>."`` (an error, so the model can correct itself); otherwise it awaits
     ``tool.invoke(call.arguments, config)``;
  3. it emits ``ToolCallCompleted`` with ``succeeded = not outcome.is_error`` and
     ``output_preview=events.preview(outcome.content)``;
  4. it appends ``tool_result_block(call identifier, outcome content, is_error=...)``.
  It returns the blocks in call order; the caller puts all of them into ONE user
  message (``types.user_tool_results_message`` takes ``ToolResultBlockParam`` blocks).

Timing: every ``occurred_at`` is ``time.time()``; ``duration_seconds`` is measured with
``time.perf_counter()`` around step 2.

Errors: an exception from ``invoke`` (anything that is not a recoverable tool error)
propagates and ends the run; this module catches nothing.

This module does NOT validate arguments or format errors (``agent_tool.py`` does) and
does NOT build the user message.
"""

import time
from collections.abc import Mapping, Sequence

from anthropic.types import ToolResultBlockParam
from langchain_core.runnables import RunnableConfig

from base_harness.observability import (
    EventDispatcher,
    EventScope,
    ToolCallCompleted,
    ToolCallStarted,
)
from base_harness.tools.agent_tool import AgentTool, ToolOutcome
from base_harness.types import ToolCall, ToolName, tool_result_block

# ---- Execution ----


async def execute_tool_calls(
    calls: Sequence[ToolCall],
    tools: Mapping[ToolName, AgentTool],
    *,
    config: RunnableConfig,
    events: EventDispatcher,
    scope: EventScope,
) -> list[ToolResultBlockParam]:
    """Run ``calls`` one after another and return their ``tool_result`` blocks in order."""
    blocks: list[ToolResultBlockParam] = []

    for call in calls:
        # ---- 1. Started ----
        events.emit(
            ToolCallStarted(
                scope=scope,
                occurred_at=time.time(),
                tool_name=call.tool_name,
                tool_call_identifier=call.tool_call_identifier,
                arguments_preview=events.preview(call.arguments),
            )
        )

        # ---- 2. Outcome: an unknown name is an error the model can correct ----
        started_at = time.perf_counter()
        tool = tools.get(call.tool_name)

        if tool is None:
            available_names = ", ".join(sorted(tools))
            outcome = ToolOutcome(
                f"Unknown tool '{call.tool_name}'. Available tools: {available_names}.", True
            )
        else:
            outcome = await tool.invoke(call.arguments, config)

        duration_seconds = time.perf_counter() - started_at

        # ---- 3. Completed ----
        events.emit(
            ToolCallCompleted(
                scope=scope,
                occurred_at=time.time(),
                tool_name=call.tool_name,
                tool_call_identifier=call.tool_call_identifier,
                succeeded=not outcome.is_error,
                duration_seconds=duration_seconds,
                output_preview=events.preview(outcome.content),
            )
        )

        # ---- 4. Result block ----
        blocks.append(
            tool_result_block(call.tool_call_identifier, outcome.content, is_error=outcome.is_error)
        )

    return blocks
