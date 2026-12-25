"""``agent_workflow_node``: embeds any agent as one node of a parent LangGraph workflow.

Contract
--------
Public name:
- ``agent_workflow_node[StateT](agent, *, task_from_state, update_from_result) ->
  Callable[..., Awaitable[dict[str, object]]]`` (LangGraph's ``add_node`` protocols name
  their parameters, so mypy rejects a positional ``Callable``). The returned node
  runs ``agent.run(task_from_state(state), config)`` and returns
  ``update_from_result(result)``.

Inputs and outputs: the parent graph owns its state and its checkpointer. The node
passes LangGraph's config to the agent unchanged, so the agent derives its child config
from it (the same ``thread_id``) and its graph, compiled with ``checkpointer=None``,
runs nested under the parent's saver.

This module does NOT build the parent graph or choose what the parent stores.
"""

from collections.abc import Awaitable, Callable
from typing import Any

from langchain_core.runnables import RunnableConfig

from base_harness.agents.agent_protocol import Agent
from base_harness.agents.agent_result import AgentResult

# ---- Node ----


def agent_workflow_node[StateT](
    agent: Agent,
    *,
    task_from_state: Callable[[StateT], str],
    update_from_result: Callable[[AgentResult[Any]], dict[str, object]],
) -> Callable[..., Awaitable[dict[str, object]]]:
    """Return a workflow node that runs ``agent`` on a task taken from the parent state."""

    async def run_agent(state: StateT, config: RunnableConfig) -> dict[str, object]:
        result = await agent.run(task_from_state(state), config)

        return update_from_result(result)

    return run_agent
