"""``GatedReactAgent``: the ReAct loop plus one gate node, whose verifier is one model call.

Contract
--------
Public name:
- ``GatedReactAgent[OutputT: BaseModel](settings, gate_settings: GateSettings, *,
  output_model, dependencies)``: an ``Agent`` over one ``AgentLoop`` with
  ``agent_kind="gated_react"``. It builds ``Gate(gate_settings, prompts.render(
  gate_settings.system_prompt, {"agent_name": settings.name, "description":
  settings.description}), <the version labels of its two prompts>)`` once and passes it to
  the loop.
  - ``name -> AgentName`` and ``description -> str`` (properties): from ``settings``;
  - ``async run(task, config) -> AgentResult[OutputT]``: delegates to the loop.

Behaviour (from the loop): the first valid ``emit_output`` goes to the verifier, once
per invocation (L10); a rejection goes back to the model as feedback, and the next valid
emit ends the run.

This module does NOT call the verifier (``gate_node.py`` does).
"""

from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from base_harness.agents.agent_dependencies import AgentDependencies
from base_harness.agents.agent_loop import AgentLoop
from base_harness.agents.agent_result import AgentResult
from base_harness.agents.agent_settings import AgentSettings, GateSettings
from base_harness.agents.gate import Gate
from base_harness.types import AgentName

# ---- Agent ----


class GatedReactAgent[OutputT: BaseModel]:
    """A ReAct agent whose first valid output is reviewed by one verifier call."""

    def __init__(
        self,
        settings: AgentSettings,
        gate_settings: GateSettings,
        *,
        output_model: type[OutputT],
        dependencies: AgentDependencies,
    ) -> None:
        verifier_system_prompt = dependencies.prompts.render(
            gate_settings.system_prompt,
            {"agent_name": settings.name, "description": settings.description},
        )

        review_version_label = dependencies.prompts.version_label(gate_settings.review_prompt)

        self._settings = settings
        self._loop = AgentLoop(
            settings=settings,
            agent_kind="gated_react",
            output_model=output_model,
            dependencies=dependencies,
            gate=Gate(
                gate_settings,
                verifier_system_prompt,
                (verifier_system_prompt.version_label, review_version_label),
            ),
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
