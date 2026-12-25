"""Integration: ``ReactAgent`` end to end against ``FakeClaudeServer``, with the real SDK.

Contract under test (``tools_node.py``, ``model_node.py``, ``agent_loop.py``):
1. an ``emit_output`` on the first call ends the run with the validated output;
2. an invalid emit gets its feedback as an ``is_error`` tool result, then a valid emit
   ends the run (self-healing), and the usage of both calls is summed;
3. a text-only reply, or an empty one (never appended to the history), gets the
   reminder as the next user message, then emit ends the run;
4. a tool call then emit, with one results message. The agent selects one skill and
   the call is ``load_skill``: the system prompt holds the skills index, ``load_skill``
   is in the tool list and its result holds the skill's body (skills end to end);
5. emit alongside a registered tool: the tool runs and the emit gets the emit-alone
   error, both in one message, in call order;
6. the call cap raises ``AgentIterationLimitError``.
"""

from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any

import pytest
from langchain_core.runnables import RunnableConfig

from base_harness.agents import AgentDependencies, AgentResult, AgentSettings, ReactAgent
from base_harness.agents.tools_node import EMIT_ALONE_TEXT, REMINDER_TEXT
from base_harness.config import HarnessDataModel
from base_harness.errors import AgentIterationLimitError
from base_harness.skills import Skill, skills_index_text
from base_harness.testing import (
    FakeClaudeServer,
    RequestJournal,
    ScriptedPolicy,
    SimulatedReply,
    SimulatedResponse,
    emit_output_reply,
    multi_tool_use_reply,
    text_reply,
    tool_use_reply,
)
from base_harness.testing.simulated_responses import DEFAULT_USAGE
from base_harness.tools import NoConfiguration, ToolBindingSettings, ToolDefinition
from base_harness.types import SkillName, TokenUsage, ToolName

type DependenciesOpener = Callable[..., AbstractAsyncContextManager[AgentDependencies]]
type SettingsFactory = Callable[..., AgentSettings]


class Answer(HarnessDataModel):
    total: int


class AddArguments(HarnessDataModel):
    a: int
    b: int


def add(arguments: AddArguments, configuration: NoConfiguration) -> str:
    return str(arguments.a + arguments.b)


ADD_TOOL = ToolDefinition(ToolName("add"), "Add two numbers.", AddArguments, NoConfiguration, add)
APPLES = Skill(SkillName("apples"), "How to count apples.", "Count each apple once.")


async def run_agent(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    settings: AgentSettings,
    replies: Sequence[SimulatedReply],
    **dependency_fields: Any,
) -> tuple[AgentResult[Answer], RequestJournal]:
    with FakeClaudeServer(ScriptedPolicy(replies)) as server:
        async with open_agent_dependencies(server, **dependency_fields) as dependencies:
            agent = ReactAgent(settings, output_model=Answer, dependencies=dependencies)
            result = await agent.run("Count the apples.", root_config)

    server.journal.assert_no_failures()
    return result, server.journal


async def test_an_emit_on_the_first_call_ends_the_run(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
) -> None:
    replies = [emit_output_reply({"total": 3})]
    result, journal = await run_agent(
        open_agent_dependencies, root_config, agent_settings("counter"), replies
    )

    assert (result.output, result.output_json, result.model_call_count) == (
        Answer(total=3),
        {"total": 3},
        1,
    )
    assert result.usage == TokenUsage(input_tokens=10, output_tokens=5)
    [request] = journal.requests
    assert request.tool_names == ("emit_output",)


async def test_an_invalid_emit_gets_feedback_then_a_valid_emit_ends_the_run(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
) -> None:
    replies = [emit_output_reply({"total": "three"}), emit_output_reply({"total": 3})]
    result, journal = await run_agent(
        open_agent_dependencies, root_config, agent_settings("counter"), replies
    )

    [feedback] = journal.requests[1].last_tool_results
    assert feedback["is_error"] is True
    assert str(feedback["content"]).startswith("The arguments are invalid:\n- total: ")
    assert (result.output, result.model_call_count) == (Answer(total=3), 2)
    assert result.usage == TokenUsage(input_tokens=20, output_tokens=10)


@pytest.mark.parametrize(
    "first_reply",
    [text_reply("There are 3 apples."), SimulatedResponse((), "end_turn", DEFAULT_USAGE)],
    ids=["text", "empty"],
)
async def test_a_reply_without_a_call_gets_the_reminder_then_emit_ends_the_run(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
    first_reply: SimulatedResponse,
) -> None:
    replies = [first_reply, emit_output_reply({"total": 3})]
    result, journal = await run_agent(
        open_agent_dependencies, root_config, agent_settings("counter"), replies
    )

    assert journal.requests[1].last_user_text == REMINDER_TEXT
    assert (result.output, result.model_call_count) == (Answer(total=3), 2)


async def test_a_load_skill_call_then_emit_uses_one_results_message(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
) -> None:
    settings = agent_settings("counter", skills=(APPLES.name,))
    replies = [
        tool_use_reply("load_skill", {"skill_name": "apples"}),
        emit_output_reply({"total": 3}),
    ]
    result, journal = await run_agent(
        open_agent_dependencies, root_config, settings, replies, skills={APPLES.name: APPLES}
    )

    first, second = journal.requests
    assert skills_index_text([APPLES]) in first.system_text
    assert first.tool_names == ("load_skill", "emit_output")
    assert len(second.messages) == 3
    [skill_result] = second.last_tool_results
    assert (skill_result["content"], skill_result["is_error"]) == (APPLES.body, False)
    assert result.output == Answer(total=3)


async def test_an_emit_alongside_a_tool_gets_the_emit_alone_error(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
) -> None:
    settings = agent_settings("counter", tools=(ToolBindingSettings(name="add"),))
    replies = [
        multi_tool_use_reply([("add", {"a": 1, "b": 2}), ("emit_output", {"total": 3})]),
        emit_output_reply({"total": 3}),
    ]
    result, journal = await run_agent(
        open_agent_dependencies, root_config, settings, replies, tool_definitions=[ADD_TOOL]
    )

    assert journal.requests[0].tool_names == ("add", "emit_output")
    added, emitted = journal.requests[1].last_tool_results
    assert (added["content"], added["is_error"]) == ("3", False)
    assert (emitted["content"], emitted["is_error"]) == (EMIT_ALONE_TEXT, True)
    assert result.output == Answer(total=3)


async def test_the_call_cap_raises_the_iteration_limit_error(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
) -> None:
    settings = agent_settings("counter", max_model_calls=2)
    policy = ScriptedPolicy([text_reply("One."), text_reply("Two.")])

    with FakeClaudeServer(policy) as server:
        async with open_agent_dependencies(server) as dependencies:
            agent = ReactAgent(settings, output_model=Answer, dependencies=dependencies)

            with pytest.raises(AgentIterationLimitError) as caught:
                await agent.run("Count the apples.", root_config)

    assert caught.value.message == "counter reached its cap of 2 model calls."
    assert len(server.journal.requests) == 2
