"""``ReactAgent``: the brief's ReAct agent with Pydantic-validated structured output.

Contract
--------
Public name:
- ``ReactAgent[OutputT: BaseModel](settings: AgentSettings, *, output_model,
  dependencies)``: an ``Agent`` over one ``AgentLoop`` with ``agent_kind="react"`` and no
  gate (composition, not inheritance).
  - ``name -> AgentName`` and ``description -> str`` (properties): from ``settings``;
  - ``async run(task, config) -> AgentResult[OutputT]``: delegates to the loop.

Errors: the loop's construction errors (unknown tools or skills, duplicate or reserved
tool names, prompt errors) raise from the constructor; run errors from ``run``.

This module does NOT build graphs (``agent_loop.py`` does).
"""

from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from base_harness.agents.agent_dependencies import AgentDependencies
from base_harness.agents.agent_loop import AgentLoop
from base_harness.agents.agent_result import AgentResult
from base_harness.agents.agent_settings import AgentSettings
from base_harness.types import AgentName

# ---- Agent ----


class ReactAgent[OutputT: BaseModel]:
    """A ReAct agent that ends with output validated by its ``output_model``."""

    def __init__(
        self,
        settings: AgentSettings,
        *,
        output_model: type[OutputT],
        dependencies: AgentDependencies,
    ) -> None:
        self._settings = settings
        self._loop = AgentLoop(
            settings=settings,
            agent_kind="react",
            output_model=output_model,
            dependencies=dependencies,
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
