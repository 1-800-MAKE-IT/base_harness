"""The agent graph: ``call_model → execute_tools → (call_model | gate | END)`` as LangGraph.

Contract
--------
Public names:
- Node names: ``CALL_MODEL = "call_model"``, ``EXECUTE_TOOLS = "execute_tools"`` and
  ``GATE = "gate"``.
- ``route_after_tools(state) -> str``: ``END`` when ``output`` is not ``None``; ``GATE``
  when ``candidate_output`` is not ``None``; otherwise ``CALL_MODEL``.
- ``route_after_gate(state) -> str``: ``END`` when ``output`` is not ``None``; otherwise
  ``CALL_MODEL``.
- ``build_agent_graph(parts) -> CompiledStateGraph``: ``StateGraph(AgentState)`` with
  ``START → call_model → execute_tools``, ``route_after_tools`` after the tools and, only
  when ``parts.gate`` is set, the ``gate`` node with ``route_after_gate``. It compiles
  with ``checkpointer=None`` (a nested agent uses its parent's saver) and
  ``name=parts.settings.name``.
- ``recursion_limit_for(max_model_calls) -> int``: ``3 * max_model_calls + 5``, a
  backstop only: the call cap raises first.

This module does NOT run graphs (``agent_loop.py`` does).
"""

from typing import Final

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from base_harness.agents.agent_state import AgentState
from base_harness.agents.gate_node import build_gate_node
from base_harness.agents.loop_parts import LoopParts
from base_harness.agents.model_node import build_model_node
from base_harness.agents.tools_node import build_tools_node

CALL_MODEL: Final = "call_model"
EXECUTE_TOOLS: Final = "execute_tools"
GATE: Final = "gate"

# ---- Routes ----


def route_after_tools(state: AgentState) -> str:
    """Return where the run goes after the tools node."""
    if state["output"] is not None:
        return END

    if state["candidate_output"] is not None:
        return GATE

    return CALL_MODEL


def route_after_gate(state: AgentState) -> str:
    """Return where the run goes after the gate node."""
    if state["output"] is not None:
        return END

    return CALL_MODEL


# ---- Graph ----


def build_agent_graph(
    parts: LoopParts,
) -> CompiledStateGraph[AgentState, None, AgentState, AgentState]:
    """Return the compiled agent graph described by ``parts``."""
    graph = StateGraph(AgentState)

    graph.add_node(CALL_MODEL, build_model_node(parts))
    graph.add_node(EXECUTE_TOOLS, build_tools_node(parts))

    graph.add_edge(START, CALL_MODEL)
    graph.add_edge(CALL_MODEL, EXECUTE_TOOLS)
    graph.add_conditional_edges(EXECUTE_TOOLS, route_after_tools)

    # ---- The gate, only for a gated agent ----
    if parts.gate is not None:
        graph.add_node(GATE, build_gate_node(parts))
        graph.add_conditional_edges(GATE, route_after_gate)

    return graph.compile(checkpointer=None, name=parts.settings.name)


# ---- Recursion backstop ----


def recursion_limit_for(max_model_calls: int) -> int:
    """Return the LangGraph recursion limit for ``max_model_calls``; the call cap hits first."""
    return 3 * max_model_calls + 5
