"""``AgentState``: the one simple LangGraph state of an agent invocation (L4).

Contract
--------
Public names:
- ``AgentState(TypedDict)``: six fields, plain JSON values only, so checkpoints hold no
  custom classes:
  - ``messages``: the conversation, append-only (``operator.add`` reducer);
  - ``model_call_count``: the model calls of this invocation (the gate's call excluded);
  - ``usage``: the ``TokenUsageDict`` of this invocation's own model calls (the gate's
    call included);
  - ``candidate_output``: an accepted ``emit_output`` awaiting the gate, or ``None``;
  - ``gate_has_run``: whether the gate verifier has already been called;
  - ``output``: the final validated output as JSON, or ``None`` until the run ends.
- ``initial_agent_state(task) -> AgentState``: one user text message holding ``task``,
  zero calls, zero usage, no candidate, the gate not run and no output.

Invariants: one invocation is one task and gives one validated output; there are no
turns and no per-turn resets. A subagent is a separate graph with its own state.

This module does NOT define nodes or routes (``model_node.py``, ``tools_node.py``,
``gate_node.py`` and ``graph_builder.py`` do).
"""

import operator
from typing import Annotated, TypedDict

from base_harness.types import ConversationMessage, TokenUsage, TokenUsageDict, user_text_message

# ---- State ----


class AgentState(TypedDict):
    """The state of one agent invocation; plain JSON values only."""

    messages: Annotated[list[ConversationMessage], operator.add]  # append-only
    model_call_count: int
    usage: TokenUsageDict  # this invocation's own model calls
    candidate_output: dict[str, object] | None  # accepted emit awaiting the gate
    gate_has_run: bool
    output: dict[str, object] | None  # the final validated output (JSON)


# ---- Initial state ----


def initial_agent_state(task: str) -> AgentState:
    """Return the state an invocation starts from: the task as the only message."""
    return AgentState(
        messages=[user_text_message(task)],
        model_call_count=0,
        usage=TokenUsage().to_dict(),
        candidate_output=None,
        gate_has_run=False,
        output=None,
    )
