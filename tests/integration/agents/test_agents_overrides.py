"""Integration: ``RunSettings`` overrides reach the named agent only.

Contract under test (``model_node.py``, ``loop_parts.py``): the run's overrides for an
agent's name change its model, its effort and its call cap. Two ``ReactAgent``s run one
after the other under one root config (one run context and one budget, as in a workflow)
whose ``RunSettings`` override ``reporter`` only. Against ``FakeClaudeServer`` (anthropic
surface, so the wire id is the neutral id) each agent first replies with text:
``planner`` keeps its configured model and cap and goes on to emit, while ``reporter``
sends the overriding model and effort and stops at its cap of one call.
"""

from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

import pytest

from base_harness.agents import AgentDependencies, AgentSettings, ReactAgent
from base_harness.config import HarnessDataModel
from base_harness.errors import AgentIterationLimitError
from base_harness.runtime import (
    AgentRuntimeOverrides,
    RunBudgetSettings,
    RunSettings,
    build_root_runnable_config,
)
from base_harness.testing import FakeClaudeServer, ScriptedPolicy, emit_output_reply, text_reply
from base_harness.types import EffortLevel, ThreadId

type DependenciesOpener = Callable[..., AbstractAsyncContextManager[AgentDependencies]]
type SettingsFactory = Callable[..., AgentSettings]


class Answer(HarnessDataModel):
    total: int


async def test_run_overrides_change_one_agent_only(
    open_agent_dependencies: DependenciesOpener,
    agent_settings: SettingsFactory,
) -> None:
    overrides = AgentRuntimeOverrides(
        model_identifier="claude-sonnet-5-5", effort=EffortLevel.LOW, max_model_calls=1
    )
    config = build_root_runnable_config(
        thread_id=ThreadId("thread-1"),
        run_settings=RunSettings(agent_overrides={"reporter": overrides}),
        budget_settings=RunBudgetSettings(),
        recursion_limit=100,
    )
    replies = [text_reply("Three."), emit_output_reply({"total": 3}), text_reply("Three.")]

    with FakeClaudeServer(ScriptedPolicy(replies)) as server:
        async with open_agent_dependencies(server) as dependencies:
            planner, reporter = (
                ReactAgent(agent_settings(name), output_model=Answer, dependencies=dependencies)
                for name in ("planner", "reporter")
            )
            await planner.run("Count the apples.", config)

            with pytest.raises(AgentIterationLimitError, match="reporter reached its cap of 1"):
                await reporter.run("Count the apples.", config)

    server.journal.assert_no_failures()
    planner_request, _, reporter_request = server.journal.requests
    assert planner_request.model_identifier == "claude-opus-5-5"
    assert "output_config" not in planner_request.body
    assert reporter_request.model_identifier == "claude-sonnet-5-5"
    assert reporter_request.body["output_config"] == {"effort": "low"}
