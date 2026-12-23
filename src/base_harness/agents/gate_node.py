"""The ``gate`` node: one structured-output verifier call on the candidate output (L10).

Contract
--------
Public name:
- ``build_gate_node(parts) -> async node(state, config) -> dict`` does these steps in
  order (``parts.gate`` is set: the graph has this node only for a gated agent):
  1. ``emit_call`` is the single ``emit_output`` call of the last message; ``task`` is
     the text of the first message;
  2. ``review`` renders ``gate.settings.review_prompt`` with ``task``, ``transcript``
     (``render_transcript`` of the messages, cut to ``transcript_max_characters``) and
     ``candidate_output_json`` (``json.dumps(..., indent=2, sort_keys=True)``);
  3. ONE model call, with no tools and no loop: the gate's own model settings (run
     overrides do not apply), the gate's system prompt, one user message holding the
     review, and ``output_schema=GateVerdict.model_json_schema()``;
  4. ``GateVerdict.model_validate_json(<reply text>, strict=True)``; a
     ``ValidationError`` raises ``ModelResponseInvalidError("The gate verdict did not
     match its schema.")`` from it (structured outputs should make this impossible);
  5. emits ``GateVerdictIssued`` with both prompt version labels;
  6. the update always holds the summed ``usage``, ``"candidate_output": None`` and
     ``"gate_has_run": True``; the gate call does not count towards ``max_model_calls``;
  7. approved: it adds ``"output": state["candidate_output"]``;
  8. it answers the emit call in one user message: ``ACCEPTED_TEXT`` when approved, else
     the reviewer's feedback with ``is_error=True``, so the model revises and emits again.

This module does NOT route (``graph_builder.py``) or validate the agent's own output.
"""

import json
import time
from collections.abc import Awaitable, Callable
from typing import cast

from langchain_core.runnables import RunnableConfig
from pydantic import ValidationError

from base_harness.agents.agent_state import AgentState
from base_harness.agents.gate import Gate, GateVerdict
from base_harness.agents.loop_parts import LoopParts, scope_of
from base_harness.agents.tools_node import ACCEPTED_TEXT
from base_harness.agents.transcript import render_transcript
from base_harness.errors import ModelResponseInvalidError
from base_harness.models import ModelRequest
from base_harness.observability import GateVerdictIssued
from base_harness.runtime import read_run_context
from base_harness.types import (
    TokenUsage,
    text_of_message,
    tool_calls_in_message,
    tool_result_block,
    user_text_message,
    user_tool_results_message,
)

# ---- Node ----


def build_gate_node(
    parts: LoopParts,
) -> Callable[..., Awaitable[dict[str, object]]]:
    """Return the ``gate`` node of the gated agent described by ``parts``."""
    # The graph builder adds this node only when the agent has a gate.
    gate = cast(Gate, parts.gate)
    events = parts.dependencies.events

    async def run_gate(state: AgentState, config: RunnableConfig) -> dict[str, object]:
        context = read_run_context(config)
        scope = scope_of(context)

        # ---- 1. The emit call under review, and the task ----
        [emit_call] = tool_calls_in_message(state["messages"][-1])
        task = text_of_message(state["messages"][0])

        # ---- 2. The review message ----
        transcript = render_transcript(
            state["messages"], max_characters=gate.settings.transcript_max_characters
        )
        review = parts.dependencies.prompts.render(
            gate.settings.review_prompt,
            {
                "task": task,
                "transcript": transcript,
                "candidate_output_json": json.dumps(
                    state["candidate_output"], indent=2, sort_keys=True
                ),
            },
        )

        # ---- 3. One single model call: no tools, no loop ----
        response = await parts.dependencies.model_client.call(
            ModelRequest(
                scope,
                gate.settings.model,
                gate.system_prompt.text,
                (user_text_message(review.text),),
                (),
                context.budget,
                output_schema=GateVerdict.model_json_schema(),
            )
        )

        # ---- 4. The verdict ----
        try:
            verdict = GateVerdict.model_validate_json(
                text_of_message(response.message), strict=True
            )
        except ValidationError as error:
            raise ModelResponseInvalidError("The gate verdict did not match its schema.") from error

        # ---- 5. The event ----
        events.emit(
            GateVerdictIssued(
                scope=scope,
                occurred_at=time.time(),
                approved=verdict.approved,
                feedback_preview=events.preview(verdict.feedback),
                prompt_version_labels=(gate.system_prompt.version_label, review.version_label),
            )
        )

        # ---- 6. Always: usage, the candidate cleared, the gate marked as run ----
        usage = TokenUsage.from_dict(state["usage"]) + response.usage
        update: dict[str, object] = {
            "usage": usage.to_dict(),
            "candidate_output": None,
            "gate_has_run": True,
        }

        # ---- 7. Approved: the candidate is the output; rejected: the feedback goes back ----
        if verdict.approved:
            result_text = ACCEPTED_TEXT
            update["output"] = state["candidate_output"]
        else:
            result_text = (
                f"A reviewer rejected this output. Feedback: {verdict.feedback}\n"
                "Revise your work and call emit_output again."
            )

        # ---- 8. The emit call is answered either way ----
        result_block = tool_result_block(
            emit_call.tool_call_identifier, result_text, is_error=not verdict.approved
        )
        update["messages"] = [user_tool_results_message([result_block])]

        return update

    return run_gate
