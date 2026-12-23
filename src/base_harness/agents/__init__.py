"""Agents: ReAct, gated ReAct and supervisors, three classes over one LangGraph loop.

Contract
--------
The brief's four agents, with one engine (``AgentLoop``, composition, not inheritance):
- ReAct with structured output: ``ReactAgent``;
- gated ReAct: ``GatedReactAgent``, the same loop plus one gate node whose verifier is
  one single structured-output model call (L10);
- a supervisor with a ReAct subagent: ``SupervisorAgent(subagents=[a ReactAgent])``;
- a supervisor with a gated subagent: ``SupervisorAgent(subagents=[a GatedReactAgent])``.
Every agent is a compiled graph with one simple ``AgentState`` (L4) and ends with output
validated by its injected Pydantic ``output_model`` through the ``emit_output`` tool
(L9); invalid output goes back to the model as feedback, bounded by
``max_model_calls``. Subagents are separate graphs run through a ``DelegationTool``.

This package re-exports exactly: ``AgentSettings``, ``GateSettings``, ``AgentResult``,
``Agent``, ``AgentDependencies``, ``GateVerdict``, ``ReactAgent``, ``GatedReactAgent``,
``SupervisorAgent``, ``DelegationTool`` and ``agent_workflow_node``. Everything else is
imported from its module.

Layering: layer 5. It imports every lower package and ``langgraph``.
"""

from base_harness.agents.agent_dependencies import AgentDependencies
from base_harness.agents.agent_protocol import Agent
from base_harness.agents.agent_result import AgentResult
from base_harness.agents.agent_settings import AgentSettings, GateSettings
from base_harness.agents.delegation_tool import DelegationTool
from base_harness.agents.gate import GateVerdict
from base_harness.agents.gated_react_agent import GatedReactAgent
from base_harness.agents.react_agent import ReactAgent
from base_harness.agents.supervisor_agent import SupervisorAgent
from base_harness.agents.workflow_node import agent_workflow_node

__all__ = [
    "Agent",
    "AgentDependencies",
    "AgentResult",
    "AgentSettings",
    "DelegationTool",
    "GateSettings",
    "GateVerdict",
    "GatedReactAgent",
    "ReactAgent",
    "SupervisorAgent",
    "agent_workflow_node",
]
