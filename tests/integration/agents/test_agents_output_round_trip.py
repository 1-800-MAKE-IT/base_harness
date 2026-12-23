"""Integration: an output model whose JSON dump differs from its input survives a whole run.

Contract under test (``tools_node.py``, ``agent_loop.py``): the emitted output is
validated, stored in the state as JSON, then validated again as the result. So it is
stored in the form the model accepts back: an aliased field keeps its alias, and a
computed field, which ``extra="forbid"`` would reject, is left out.

The run goes through ``FakeClaudeServer`` with the real SDK.
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from langchain_core.runnables import RunnableConfig
from pydantic import Field, computed_field

from base_harness.agents import AgentDependencies, AgentSettings, ReactAgent
from base_harness.config import HarnessDataModel
from base_harness.testing import FakeClaudeServer, ScriptedPolicy, emit_output_reply

type DependenciesOpener = Callable[..., AbstractAsyncContextManager[AgentDependencies]]
type SettingsFactory = Callable[..., AgentSettings]


class Basket(HarnessDataModel):
    total: int = Field(alias="grandTotal")

    @computed_field  # type: ignore[prop-decorator]  # mypy does not support this Pydantic pair
    @property
    def is_empty(self) -> bool:
        return self.total == 0


async def test_an_aliased_and_a_computed_field_survive_the_run(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
) -> None:
    with FakeClaudeServer(ScriptedPolicy([emit_output_reply({"grandTotal": 3})])) as server:
        async with open_agent_dependencies(server) as dependencies:
            agent = ReactAgent(
                agent_settings("counter"), output_model=Basket, dependencies=dependencies
            )
            result = await agent.run("Count the apples.", root_config)

    server.journal.assert_no_failures()
    assert (result.output.total, result.output_json) == (3, {"grandTotal": 3})
