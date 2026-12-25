"""Integration: a workflow of two agents fails, then resumes from its SQLite checkpoint.

Contract under test (``workflow_node.py``, ``graph_builder.py``, ``checkpointer_factory.py``):
- a two-node parent graph, compiled with the saver from ``open_checkpointer``, runs two
  ``ReactAgent``s in sequence; each node takes its task from the parent state and stores
  its agent's output JSON back into it;
- when the second agent fails after its first model call, the run can be resumed: with the
  same thread, a newly opened saver on the same SQLite file and ``ainvoke(None, ...)``. The
  first agent does not run again, and the second continues its own conversation, because its
  graph is nested under the parent's saver.

Everything is real: LangGraph, aiosqlite, the SDK and the SQLite file.
"""

import json
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path
from typing import Any, TypedDict

import pytest
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from base_harness.agents import (
    AgentDependencies,
    AgentResult,
    AgentSettings,
    ReactAgent,
    agent_workflow_node,
)
from base_harness.checkpointing import CheckpointerKind, CheckpointerSettings, open_checkpointer
from base_harness.config import HarnessDataModel
from base_harness.errors import ModelRequestInvalidError
from base_harness.runtime import RunBudgetSettings, RunSettings, build_root_runnable_config
from base_harness.testing import (
    FakeClaudeServer,
    ScriptedPolicy,
    SimulatedReply,
    emit_output_reply,
    invalid_request,
    text_reply,
)
from base_harness.types import ThreadId

type DependenciesOpener = Callable[..., AbstractAsyncContextManager[AgentDependencies]]
type SettingsFactory = Callable[..., AgentSettings]


class Note(HarnessDataModel):
    text: str


class WorkflowState(TypedDict):
    topic: str
    plan: dict[str, object] | None
    report: dict[str, object] | None


def plan_task(state: WorkflowState) -> str:
    return f"Plan how to count the {state['topic']}."


def store_plan(result: AgentResult[Any]) -> dict[str, object]:
    return {"plan": result.output_json}


def report_task(state: WorkflowState) -> str:
    return f"Report on this plan: {json.dumps(state['plan'])}"


def store_report(result: AgentResult[Any]) -> dict[str, object]:
    return {"report": result.output_json}


def run_config() -> RunnableConfig:
    """Return the root config of a new run (new run identifier, new budget) on one thread."""
    return build_root_runnable_config(
        thread_id=ThreadId("thread-1"),
        run_settings=RunSettings(),
        budget_settings=RunBudgetSettings(),
        recursion_limit=100,
    )


@asynccontextmanager
async def open_workflow(
    dependencies: AgentDependencies, agent_settings: SettingsFactory, sqlite_path: Path
) -> AsyncIterator[CompiledStateGraph[WorkflowState]]:
    """Yield the two-agent workflow on a newly opened saver for ``sqlite_path``."""
    planner = ReactAgent(agent_settings("planner"), output_model=Note, dependencies=dependencies)
    reporter = ReactAgent(agent_settings("reporter"), output_model=Note, dependencies=dependencies)

    graph = StateGraph(WorkflowState)
    graph.add_node(
        "plan",
        agent_workflow_node(planner, task_from_state=plan_task, update_from_result=store_plan),
    )
    graph.add_node(
        "report",
        agent_workflow_node(reporter, task_from_state=report_task, update_from_result=store_report),
    )
    graph.add_edge(START, "plan").add_edge("plan", "report").add_edge("report", END)

    settings = CheckpointerSettings(kind=CheckpointerKind.SQLITE, sqlite_path=sqlite_path)

    async with open_checkpointer(settings) as saver:
        assert saver is not None
        yield graph.compile(checkpointer=saver)


async def test_a_failed_workflow_resumes_from_its_checkpoint(
    tmp_path: Path,
    open_agent_dependencies: DependenciesOpener,
    agent_settings: SettingsFactory,
) -> None:
    sqlite_path = tmp_path / "new folder" / "workflow.sqlite"
    replies: list[SimulatedReply] = [
        emit_output_reply({"text": "Count each apple once."}),
        text_reply("Let me think."),
        invalid_request("The run fails here."),
        emit_output_reply({"text": "There are 3 apples."}),
    ]

    with FakeClaudeServer(ScriptedPolicy(replies)) as server:
        async with open_agent_dependencies(server) as dependencies:
            # ---- The first run fails inside the second agent ----
            async with open_workflow(dependencies, agent_settings, sqlite_path) as workflow:
                with pytest.raises(ModelRequestInvalidError, match="The run fails here"):
                    await workflow.ainvoke(
                        {"topic": "apples", "plan": None, "report": None}, run_config()
                    )

            # ---- A new run on the same thread continues where it stopped ----
            async with open_workflow(dependencies, agent_settings, sqlite_path) as workflow:
                final_state = await workflow.ainvoke(None, run_config())

    server.journal.assert_no_failures()
    failed_request, resumed_request = server.journal.requests[2:]
    assert "Count each apple once." in str(resumed_request.messages[0])
    assert resumed_request.messages == failed_request.messages
    assert final_state == {
        "topic": "apples",
        "plan": {"text": "Count each apple once."},
        "report": {"text": "There are 3 apples."},
    }
