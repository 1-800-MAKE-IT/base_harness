"""Integration: a wrong agent configuration fails when the agent is built, before any call.

Contract under test (``agent_loop.py``, the constructor)
--------------------------------------------------------
- A skill that no skills directory holds raises ``SkillNotFoundError``.
- The same tool bound twice raises ``DuplicateToolError``, and so does a registered tool that
  takes the reserved name ``emit_output``.

The fake server's empty script proves that no request is sent.
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from typing import Any

import pytest

from base_harness.agents import AgentDependencies, AgentSettings, ReactAgent
from base_harness.config import HarnessDataModel
from base_harness.errors import DuplicateToolError, HarnessError, SkillNotFoundError
from base_harness.testing import FakeClaudeServer, ScriptedPolicy
from base_harness.tools import NoConfiguration, ToolBindingSettings, ToolDefinition
from base_harness.types import ToolName

type DependenciesOpener = Callable[..., AbstractAsyncContextManager[AgentDependencies]]
type SettingsFactory = Callable[..., AgentSettings]


class Text(HarnessDataModel):
    text: str


def echo(arguments: Text, configuration: NoConfiguration) -> str:
    return arguments.text


def echo_tool(name: str) -> ToolDefinition[Text, NoConfiguration]:
    return ToolDefinition(ToolName(name), "Repeat a text.", Text, NoConfiguration, echo)


ECHO_BINDING = ToolBindingSettings(name="echo")


@pytest.mark.parametrize(
    ("fields", "error_type"),
    [
        ({"skills": ("pears",)}, SkillNotFoundError),
        ({"tools": (ECHO_BINDING, ECHO_BINDING)}, DuplicateToolError),
        ({"tools": (ToolBindingSettings(name="emit_output"),)}, DuplicateToolError),
    ],
    ids=["unknown skill", "repeated tool", "reserved name"],
)
async def test_a_wrong_agent_configuration_fails_when_the_agent_is_built(
    open_agent_dependencies: DependenciesOpener,
    agent_settings: SettingsFactory,
    fields: dict[str, Any],
    error_type: type[HarnessError],
) -> None:
    tools = [echo_tool("echo"), echo_tool("emit_output")]

    with FakeClaudeServer(ScriptedPolicy([])) as server:
        async with open_agent_dependencies(server, tool_definitions=tools) as dependencies:
            with pytest.raises(error_type):
                ReactAgent(
                    agent_settings("counter", **fields),
                    output_model=Text,
                    dependencies=dependencies,
                )
