"""``SupervisorAgent``: an agent that delegates to its subagents through delegation tools.

Contract
--------
Public name:
- ``SupervisorAgent[OutputT: BaseModel](settings, *, subagents: Sequence[Agent],
  output_model, dependencies)``: an ``Agent`` over one ``AgentLoop`` with
  ``agent_kind="supervisor"`` and ``extra_tools=[DelegationTool(s) for s in
  subagents]``. An empty ``subagents`` raises ``ConfigurationError("A supervisor needs
  at least one subagent.")``.
  - ``name -> AgentName`` and ``description -> str`` (properties): from ``settings``;
  - ``async run(task, config) -> AgentResult[OutputT]``: delegates to the loop.

The brief's two supervisors are ``SupervisorAgent(subagents=[a ReactAgent])`` and
``SupervisorAgent(subagents=[a GatedReactAgent])``. Each subagent is a separate compiled
graph with its own state (L4); the supervisor also ends with validated output.

This module does NOT run subagents (``delegation_tool.py`` does).
"""

from collections.abc import Sequence

from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from base_harness.agents.agent_dependencies import AgentDependencies
from base_harness.agents.agent_loop import AgentLoop
from base_harness.agents.agent_protocol import Agent
from base_harness.agents.agent_result import AgentResult
from base_harness.agents.agent_settings import AgentSettings
from base_harness.agents.delegation_tool import DelegationTool
from base_harness.errors import ConfigurationError
from base_harness.types import AgentName

# ---- Agent ----


class SupervisorAgent[OutputT: BaseModel]:
    """An agent with one ``delegate_to_<name>`` tool per subagent."""

    def __init__(
        self,
        settings: AgentSettings,
        *,
        subagents: Sequence[Agent],
        output_model: type[OutputT],
        dependencies: AgentDependencies,
    ) -> None:
        if not subagents:
            raise ConfigurationError("A supervisor needs at least one subagent.")

        self._settings = settings
        self._loop = AgentLoop(
            settings=settings,
            agent_kind="supervisor",
            output_model=output_model,
            dependencies=dependencies,
            extra_tools=[DelegationTool(subagent) for subagent in subagents],
        )

    @property
    def name(self) -> AgentName:
        """The agent's unique name."""
        return AgentName(self._settings.name)

    @property
    def description(self) -> str:
        """What the agent does."""
        return self._settings.description

    async def run(self, task: str, config: RunnableConfig) -> AgentResult[OutputT]:
        """Run one invocation on ``task`` and return its validated result."""
        return await self._loop.run(task, config)
