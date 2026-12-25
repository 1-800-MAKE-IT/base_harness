"""Integration: ``SupervisorAgent`` over a ``GatedReactAgent``, against ``FakeClaudeServer``.

Contract under test
-------------------
The brief's fourth agent type, end to end. The supervisor
delegates once, the subagent's output passes its gate, and the supervisor emits. The
test checks the exact order of the run's events (``agent_loop.py``, ``model_node.py``,
``tools_node.py``, ``gate_node.py`` and the executor), each with the path of the agent it
belongs to, and that they all share one ``thread_id``.
"""

import json
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

from langchain_core.runnables import RunnableConfig

from base_harness.agents import (
    AgentDependencies,
    AgentSettings,
    GatedReactAgent,
    GateSettings,
    SupervisorAgent,
)
from base_harness.config import HarnessDataModel
from base_harness.models import ModelSettings
from base_harness.observability import GateVerdictIssued, HarnessEvent
from base_harness.testing import (
    FakeClaudeServer,
    RoutedPolicy,
    ScriptedPolicy,
    emit_output_reply,
    text_reply,
    tool_use_reply,
)
from base_harness.types import PromptName

type DependenciesOpener = Callable[..., AbstractAsyncContextManager[AgentDependencies]]
type SettingsFactory = Callable[..., AgentSettings]

GATE_SETTINGS = GateSettings(
    model=ModelSettings(model_identifier="claude-opus-5-5"),
    system_prompt=PromptName("gate_verifier_system"),
    review_prompt=PromptName("gate_review"),
)
SUPERVISOR = ("supervisor",)
RESEARCHER = ("supervisor", "researcher")


class Answer(HarnessDataModel):
    total: int


async def test_a_gated_subagent_runs_inside_the_supervisor_with_ordered_events(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
    recorded_events: list[HarnessEvent],
) -> None:
    emit = {"total": 3}
    delegate = tool_use_reply("delegate_to_researcher", {"task": "Count the apples."})
    verdict = text_reply(json.dumps({"approved": True, "feedback": ""}))
    policy = RoutedPolicy(
        {
            "strict reviewer": ScriptedPolicy([verdict]),
            "You are researcher.": ScriptedPolicy([emit_output_reply(emit)]),
            "You are supervisor.": ScriptedPolicy([delegate, emit_output_reply(emit)]),
        }
    )

    with FakeClaudeServer(policy) as server:
        async with open_agent_dependencies(server) as dependencies:
            researcher = GatedReactAgent(
                agent_settings("researcher"),
                GATE_SETTINGS,
                output_model=Answer,
                dependencies=dependencies,
            )
            supervisor = SupervisorAgent(
                agent_settings("supervisor"),
                subagents=[researcher],
                output_model=Answer,
                dependencies=dependencies,
            )
            result = await supervisor.run("How many apples are there?", root_config)

    server.journal.assert_no_failures()
    assert result.output == Answer(total=3)
    assert {event.scope.thread_id for event in recorded_events} == {"thread-1"}
    assert [(type(event).__name__, event.scope.agent_path) for event in recorded_events] == [
        ("AgentRunStarted", SUPERVISOR),
        ("ModelCallStarted", SUPERVISOR),
        ("ModelCallCompleted", SUPERVISOR),
        ("ToolCallStarted", SUPERVISOR),
        ("AgentRunStarted", RESEARCHER),
        ("ModelCallStarted", RESEARCHER),
        ("ModelCallCompleted", RESEARCHER),
        ("StructuredOutputAccepted", RESEARCHER),
        ("ModelCallStarted", RESEARCHER),
        ("ModelCallCompleted", RESEARCHER),
        ("GateVerdictIssued", RESEARCHER),
        ("AgentRunFinished", RESEARCHER),
        ("ToolCallCompleted", SUPERVISOR),
        ("ModelCallStarted", SUPERVISOR),
        ("ModelCallCompleted", SUPERVISOR),
        ("StructuredOutputAccepted", SUPERVISOR),
        ("AgentRunFinished", SUPERVISOR),
    ]
    [issued] = [event for event in recorded_events if isinstance(event, GateVerdictIssued)]
    assert issued.approved is True
