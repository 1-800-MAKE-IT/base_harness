"""Integration: ``SupervisorAgent`` with a ``ReactAgent`` subagent, against ``FakeClaudeServer``.

Contract under test (``delegation_tool.py``, ``supervisor_agent.py``, ``agent_loop.py``).
Each agent's requests are routed by its system-prompt marker:
1. a delegation returns the subagent's output JSON as the tool result, and the
   subagent's requests never contain the supervisor's messages (only the task goes in);
2. a subagent ``AgentIterationLimitError`` (recoverable by the model) becomes an error
   tool result, the supervisor still ends with its own validated output, and the
   subagent's failed ``AgentRunFinished`` carries the error code;
3. a subagent error the model cannot recover from (a refusal) ends the whole run.
"""

from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager

import pytest
from langchain_core.runnables import RunnableConfig

from base_harness.agents import (
    AgentDependencies,
    AgentResult,
    AgentSettings,
    ReactAgent,
    SupervisorAgent,
)
from base_harness.config import HarnessDataModel
from base_harness.errors import AgentIterationLimitError, ModelRefusalError
from base_harness.observability import AgentRunFinished, HarnessEvent
from base_harness.testing import (
    FakeClaudeServer,
    RequestJournal,
    RoutedPolicy,
    ScriptedPolicy,
    SimulatedReply,
    emit_output_reply,
    refusal_reply,
    text_reply,
    tool_use_reply,
)
from base_harness.types import TokenUsage

type DependenciesOpener = Callable[..., AbstractAsyncContextManager[AgentDependencies]]
type SettingsFactory = Callable[..., AgentSettings]

SUPERVISOR_MARKER = "You are supervisor."
RESEARCHER_MARKER = "You are researcher."
SUBTASK = "Count the apples in the basket."


class Answer(HarnessDataModel):
    total: int


async def run_supervisor(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
    supervisor_replies: Sequence[SimulatedReply],
    researcher_replies: Sequence[SimulatedReply],
    *,
    researcher_max_model_calls: int = 20,
) -> tuple[AgentResult[Answer], RequestJournal]:
    policy = RoutedPolicy(
        {
            RESEARCHER_MARKER: ScriptedPolicy(researcher_replies),
            SUPERVISOR_MARKER: ScriptedPolicy(supervisor_replies),
        }
    )

    with FakeClaudeServer(policy) as server:
        async with open_agent_dependencies(server) as dependencies:
            researcher_settings = agent_settings(
                "researcher", max_model_calls=researcher_max_model_calls
            )
            researcher = ReactAgent(
                researcher_settings, output_model=Answer, dependencies=dependencies
            )
            supervisor = SupervisorAgent(
                agent_settings("supervisor"),
                subagents=[researcher],
                output_model=Answer,
                dependencies=dependencies,
            )
            result = await supervisor.run("How many apples are there?", root_config)

    server.journal.assert_no_failures()
    return result, server.journal


async def test_a_delegation_returns_the_subagent_json_and_isolates_its_messages(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
) -> None:
    result, journal = await run_supervisor(
        open_agent_dependencies,
        root_config,
        agent_settings,
        [
            tool_use_reply("delegate_to_researcher", {"task": SUBTASK}),
            emit_output_reply({"total": 3}),
        ],
        [emit_output_reply({"total": 3})],
    )

    [researcher_request] = [
        request for request in journal.requests if RESEARCHER_MARKER in request.system_text
    ]
    assert len(researcher_request.messages) == 1
    assert researcher_request.last_user_text == SUBTASK
    [delegation_result] = journal.requests[-1].last_tool_results
    assert (delegation_result["content"], delegation_result["is_error"]) == (
        '{"total": 3}',
        False,
    )
    assert result.output == Answer(total=3)


async def test_a_subagent_iteration_limit_becomes_an_error_tool_result(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
    recorded_events: list[HarnessEvent],
) -> None:
    result, journal = await run_supervisor(
        open_agent_dependencies,
        root_config,
        agent_settings,
        [
            tool_use_reply("delegate_to_researcher", {"task": SUBTASK}),
            emit_output_reply({"total": 0}),
        ],
        [text_reply("Still counting.")],
        researcher_max_model_calls=1,
    )

    [limit_result] = journal.requests[-1].last_tool_results
    assert limit_result["is_error"] is True
    assert limit_result["content"] == (
        "researcher reached its cap of 1 model calls. "
        "Hint: Give a smaller task, or raise `max_model_calls` in the agent's settings."
    )
    assert result.output == Answer(total=0)
    [failed] = [
        event
        for event in recorded_events
        if isinstance(event, AgentRunFinished) and event.outcome == "failed"
    ]
    assert failed.scope.agent_path == ("supervisor", "researcher")
    assert failed.error_code == AgentIterationLimitError.error_code
    assert failed.model_call_count == 1
    assert failed.usage == TokenUsage(input_tokens=10, output_tokens=5)


async def test_an_unrecoverable_subagent_error_ends_the_whole_run(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
) -> None:
    with pytest.raises(ModelRefusalError):
        await run_supervisor(
            open_agent_dependencies,
            root_config,
            agent_settings,
            [tool_use_reply("delegate_to_researcher", {"task": SUBTASK})],
            [refusal_reply()],
        )
