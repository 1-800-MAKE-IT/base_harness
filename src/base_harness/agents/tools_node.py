"""The ``execute_tools`` node: runs the last message's tool calls and handles ``emit_output``.

Contract
--------
Public names (fixed texts):
- ``REMINDER_TEXT``: "You have not called emit_output. Call emit_output alone with your
  final answer."
- ``EMIT_ALONE_TEXT``: "emit_output must be called alone, after you have read the other
  tool results."
- ``ACCEPTED_TEXT``: "Output accepted."

``build_tools_node(parts) -> async node(state, config) -> dict`` decides on the last
message:
1. It is not an assistant message (an empty response is not appended), or it has no
   tool calls: ``{"messages": [user_text_message(REMINDER_TEXT)]}``.
2. ``emit_output`` appears together with other calls, or more than once: the other calls
   run with ``execute_tool_calls``, each emit call is answered with
   ``tool_result_block(id, EMIT_ALONE_TEXT, is_error=True)``, and ONE user message holds
   all the results, in the original call order.
3. Exactly one ``emit_output``, alone: ``validate_tool_arguments(arguments,
   parts.output_model)``.
   - Invalid: emits ``StructuredOutputRejected`` and returns one user message with
     ``tool_result_block(id, feedback, is_error=True)`` (self-healing).
   - Valid: emits ``StructuredOutputAccepted``; with a gate that has not run it returns
     ``{"candidate_output": output_json}``; otherwise it returns the ``ACCEPTED_TEXT``
     result message and ``"output": output_json``.
4. Otherwise: every call runs with ``execute_tool_calls``, and ONE user message holds
   the results.

Errors: exceptions from tools that are not recoverable by the model propagate.

This module does NOT call models, run the gate or decide routes.
"""

import time
from collections.abc import Awaitable, Callable
from typing import Final

from langchain_core.runnables import RunnableConfig

from base_harness.agents.agent_state import AgentState
from base_harness.agents.emit_output import EMIT_OUTPUT_TOOL_NAME
from base_harness.agents.loop_parts import LoopParts, scope_of
from base_harness.observability import StructuredOutputAccepted, StructuredOutputRejected
from base_harness.runtime import read_run_context
from base_harness.tools import execute_tool_calls, validate_tool_arguments
from base_harness.types import (
    tool_calls_in_message,
    tool_result_block,
    user_text_message,
    user_tool_results_message,
)

REMINDER_TEXT: Final = (
    "You have not called emit_output. Call emit_output alone with your final answer."
)
EMIT_ALONE_TEXT: Final = (
    "emit_output must be called alone, after you have read the other tool results."
)
ACCEPTED_TEXT: Final = "Output accepted."

# ---- Node ----


def build_tools_node(
    parts: LoopParts,
) -> Callable[..., Awaitable[dict[str, object]]]:
    """Return the ``execute_tools`` node of the agent described by ``parts``."""
    events = parts.dependencies.events

    async def execute_tools(state: AgentState, config: RunnableConfig) -> dict[str, object]:
        scope = scope_of(read_run_context(config))
        last_message = state["messages"][-1]
        calls = tool_calls_in_message(last_message)
        emit_calls = [call for call in calls if call.tool_name == EMIT_OUTPUT_TOOL_NAME]

        # ---- 1. No tool call: remind the model to emit its output ----
        if last_message["role"] != "assistant" or not calls:
            return {"messages": [user_text_message(REMINDER_TEXT)]}

        # ---- 2. emit_output with other calls, or more than once ----
        if emit_calls and len(calls) > 1:
            other_calls = [call for call in calls if call.tool_name != EMIT_OUTPUT_TOOL_NAME]
            other_blocks = iter(
                await execute_tool_calls(
                    other_calls, parts.tools, config=config, events=events, scope=scope
                )
            )

            blocks = [
                tool_result_block(call.tool_call_identifier, EMIT_ALONE_TEXT, is_error=True)
                if call.tool_name == EMIT_OUTPUT_TOOL_NAME
                else next(other_blocks)
                for call in calls
            ]

            return {"messages": [user_tool_results_message(blocks)]}

        # ---- 3. Exactly one emit_output, alone ----
        if emit_calls:
            emit_call = emit_calls[0]
            validated = validate_tool_arguments(emit_call.arguments, parts.output_model)

            # ---- 3a. Invalid: the feedback goes back to the model ----
            if isinstance(validated, str):
                events.emit(
                    StructuredOutputRejected(
                        scope=scope,
                        occurred_at=time.time(),
                        feedback_preview=events.preview(validated),
                    )
                )
                feedback_block = tool_result_block(
                    emit_call.tool_call_identifier, validated, is_error=True
                )

                return {"messages": [user_tool_results_message([feedback_block])]}

            # ---- 3b. Valid: to the gate, or the final output ----
            # Dumped in the form the same model accepts back: AgentLoop validates it again.
            output_json = validated.model_dump(mode="json", by_alias=True, round_trip=True)
            events.emit(
                StructuredOutputAccepted(
                    scope=scope,
                    occurred_at=time.time(),
                    output_model_name=parts.output_model.__name__,
                )
            )

            if parts.gate is not None and not state["gate_has_run"]:
                return {"candidate_output": output_json}

            accepted_block = tool_result_block(
                emit_call.tool_call_identifier, ACCEPTED_TEXT, is_error=False
            )

            return {
                "messages": [user_tool_results_message([accepted_block])],
                "output": output_json,
            }

        # ---- 4. Ordinary tool calls: all results in one user message ----
        blocks = await execute_tool_calls(
            calls, parts.tools, config=config, events=events, scope=scope
        )

        return {"messages": [user_tool_results_message(blocks)]}

    return execute_tools
