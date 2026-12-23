"""Integration: ``agent_workflow_node`` in a parent graph with a real SQLite checkpointer.

Contract under test (``workflow_node.py``, ``graph_builder.py``):
- a two-node parent graph, compiled with the saver from ``open_checkpointer`` (SQLite on
  a ``tmp_path`` file), runs two ``ReactAgent``s in sequence against
  ``FakeClaudeServer``; each node takes its task from the parent state and stores its
  agent's output JSON back into it;
- the agent graphs, compiled with ``checkpointer=None``, run nested under the parent's
  saver, and the parent's checkpointed state holds both outputs.

Everything is real: LangGraph, aiosqlite, the SDK and the SQLite file.
"""

import json
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager
from pathlib import Path
from typing import Any, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph

from base_harness.agents import (
    AgentDependencies,
    AgentResult,
    AgentSettings,
    ReactAgent,
    agent_workflow_node,
)
from base_harness.checkpointing import CheckpointerKind, CheckpointerSettings, open_checkpointer
from base_harness.config import HarnessDataModel
from base_harness.testing import FakeClaudeServer, ScriptedPolicy, emit_output_reply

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


async def test_a_two_node_workflow_runs_two_agents_and_stores_their_outputs(
    tmp_path: Path,
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
) -> None:
    replies = [
        emit_output_reply({"text": "Count each apple once."}),
        emit_output_reply({"text": "There are 3 apples."}),
    ]
    checkpointer_settings = CheckpointerSettings(
        kind=CheckpointerKind.SQLITE, sqlite_path=tmp_path / "workflow.sqlite"
    )

    with FakeClaudeServer(ScriptedPolicy(replies)) as server:
        async with (
            open_agent_dependencies(server) as dependencies,
            open_checkpointer(checkpointer_settings) as saver,
        ):
            assert saver is not None
            planner = ReactAgent(
                agent_settings("planner"), output_model=Note, dependencies=dependencies
            )
            reporter = ReactAgent(
                agent_settings("reporter"), output_model=Note, dependencies=dependencies
            )
            plan_node = agent_workflow_node(
                planner, task_from_state=plan_task, update_from_result=store_plan
            )
            report_node = agent_workflow_node(
                reporter, task_from_state=report_task, update_from_result=store_report
            )
            graph = StateGraph(WorkflowState)
            graph.add_node("plan", plan_node)
            graph.add_node("report", report_node)
            workflow = (
                graph.add_edge(START, "plan")
                .add_edge("plan", "report")
                .add_edge("report", END)
                .compile(checkpointer=saver)
            )

            await workflow.ainvoke({"topic": "apples", "plan": None, "report": None}, root_config)
            snapshot = await workflow.aget_state(root_config)

    server.journal.assert_no_failures()
    assert "Count each apple once." in server.journal.requests[1].last_user_text
    assert snapshot.values == {
        "topic": "apples",
        "plan": {"text": "Count each apple once."},
        "report": {"text": "There are 3 apples."},
    }
