"""Integration: ``GatedReactAgent`` against ``FakeClaudeServer``, with the real SDK.

Contract under test (``gate_node.py``, ``tools_node.py``, ``graph_builder.py``). The
verifier is routed by its system-prompt marker and answers ``text_reply(<verdict
JSON>)``:
1. approved on the first review: the verifier request has the gate's own model (run
   overrides do not reach it), no tools, one user message (the task, the transcript and the
   candidate) and ``output_config.format`` set to ``GateVerdict``'s JSON schema; the gate's
   usage is in the result, while its call does not count towards the model calls;
2. rejected: the feedback goes back as an ``is_error`` tool result, the candidate is
   cleared (a text reply does not reach the gate again), and the revised
   emit goes straight to END, so the gate ran exactly once.
"""

import json
from collections.abc import Callable, Sequence
from contextlib import AbstractAsyncContextManager

from langchain_core.runnables import RunnableConfig

from base_harness.agents import (
    AgentDependencies,
    AgentResult,
    AgentSettings,
    GatedReactAgent,
    GateSettings,
    GateVerdict,
)
from base_harness.config import HarnessDataModel
from base_harness.models import ModelSettings
from base_harness.runtime import (
    AgentRuntimeOverrides,
    RunBudgetSettings,
    RunSettings,
    build_root_runnable_config,
)
from base_harness.testing import (
    FakeClaudeServer,
    RecordedRequest,
    RequestJournal,
    RoutedPolicy,
    ScriptedPolicy,
    SimulatedReply,
    emit_output_reply,
    text_reply,
)
from base_harness.types import PromptName, ThreadId, TokenUsage

type DependenciesOpener = Callable[..., AbstractAsyncContextManager[AgentDependencies]]
type SettingsFactory = Callable[..., AgentSettings]

VERIFIER_MARKER = "strict reviewer"
AGENT_MARKER = "You are counter."
GATE_SETTINGS = GateSettings(
    model=ModelSettings(model_identifier="claude-sonnet-5-5"),
    system_prompt=PromptName("gate_verifier_system"),
    review_prompt=PromptName("gate_review"),
)
REVIEW_TEXT = """# Task given to the agent
Count the apples.

# Transcript of the agent's work
USER: Count the apples.
TOOL CALL emit_output {"total": 3}

# Candidate output
{
  "total": 3
}
"""


class Answer(HarnessDataModel):
    total: int


async def run_gated_agent(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    settings: AgentSettings,
    agent_replies: Sequence[SimulatedReply],
    verifier_replies: Sequence[SimulatedReply],
) -> tuple[AgentResult[Answer], RequestJournal]:
    policy = RoutedPolicy(
        {
            VERIFIER_MARKER: ScriptedPolicy(verifier_replies),
            AGENT_MARKER: ScriptedPolicy(agent_replies),
        }
    )

    with FakeClaudeServer(policy) as server:
        async with open_agent_dependencies(server) as dependencies:
            agent = GatedReactAgent(
                settings, GATE_SETTINGS, output_model=Answer, dependencies=dependencies
            )
            result = await agent.run("Count the apples.", root_config)

    server.journal.assert_no_failures()
    return result, server.journal


def verifier_requests(journal: RequestJournal) -> list[RecordedRequest]:
    return [request for request in journal.requests if VERIFIER_MARKER in request.system_text]


async def test_an_approved_first_review_ends_the_run_after_one_verifier_call(
    open_agent_dependencies: DependenciesOpener,
    agent_settings: SettingsFactory,
) -> None:
    verdict = json.dumps({"approved": True, "feedback": ""})
    overrides = AgentRuntimeOverrides(model_identifier="claude-haiku-5-5")
    config = build_root_runnable_config(
        thread_id=ThreadId("thread-1"),
        run_settings=RunSettings(default_overrides=overrides),
        budget_settings=RunBudgetSettings(),
        recursion_limit=100,
    )
    result, journal = await run_gated_agent(
        open_agent_dependencies,
        config,
        agent_settings("counter"),
        [emit_output_reply({"total": 3})],
        [text_reply(verdict)],
    )

    [verifier_request] = verifier_requests(journal)
    assert journal.requests[0].model_identifier == "claude-haiku-5-5"
    assert verifier_request.model_identifier == "claude-sonnet-5-5"
    assert "tools" not in verifier_request.body
    assert len(verifier_request.messages) == 1
    assert verifier_request.last_user_text == REVIEW_TEXT
    assert verifier_request.body["output_config"] == {
        "format": {"type": "json_schema", "schema": GateVerdict.model_json_schema()}
    }
    assert (result.output, result.model_call_count) == (Answer(total=3), 1)
    assert result.usage == TokenUsage(input_tokens=20, output_tokens=10)
    assert [label.split("@")[0] for label in result.prompt_version_labels] == [
        "react_agent_system",
        "gate_verifier_system",
        "gate_review",
    ]


async def test_a_rejection_is_fed_back_and_the_revised_emit_skips_the_gate(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
) -> None:
    verdict = json.dumps({"approved": False, "feedback": "Recount."})
    result, journal = await run_gated_agent(
        open_agent_dependencies,
        root_config,
        agent_settings("counter"),
        [
            emit_output_reply({"total": 4}),
            text_reply("Recounting."),
            emit_output_reply({"total": 3}),
        ],
        [text_reply(verdict)],
    )

    assert len(verifier_requests(journal)) == 1
    assert len(journal.requests[3].messages) == 5  # the whole history is sent, never cut
    [rejection] = journal.requests[2].last_tool_results
    assert rejection["is_error"] is True
    assert rejection["content"] == (
        "A reviewer rejected this output. Feedback: Recount.\n"
        "Revise your work and call emit_output again."
    )
    assert (result.output, result.model_call_count) == (Answer(total=3), 3)
