"""``Agent``: the protocol every agent satisfies, so supervisors and workflows can run any agent.

Contract
--------
Public name:
- ``Agent`` (``Protocol``):
  - ``name -> AgentName`` (property): the agent's unique name;
  - ``description -> str`` (property): what the agent does;
  - ``async run(task, config) -> AgentResult[Any]``: one invocation on ``task`` under the
    caller's ``RunnableConfig``; the agent derives its own child config from it.

Implementations: ``ReactAgent``, ``GatedReactAgent`` and ``SupervisorAgent``. A
``DelegationTool`` and ``agent_workflow_node`` take any ``Agent``.

This module does NOT implement agents.
"""

from typing import Any, Protocol

from langchain_core.runnables import RunnableConfig

from base_harness.agents.agent_result import AgentResult
from base_harness.types import AgentName

# ---- Protocol ----


class Agent(Protocol):
    """Anything that runs one task to a validated output under a ``RunnableConfig``."""

    @property
    def name(self) -> AgentName:
        """The agent's unique name."""
        ...

    @property
    def description(self) -> str:
        """What the agent does."""
        ...

    async def run(self, task: str, config: RunnableConfig) -> AgentResult[Any]:
        """Run one invocation on ``task`` and return its validated result."""
        ...
