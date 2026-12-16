"""A real LangGraph check of the RunnableConfig cascade through a nested graph.

Contract under test
-------------------
- A parent graph node receives the derived config of its agent, derives a child config
  with ``derive_child_runnable_config`` and invokes a compiled child graph with it.
- The child node's ``read_run_context(config)`` sees the same thread id, the same run
  identifier and run settings, and both paths extended by the child.
- The parent graph runs with a real ``InMemorySaver``, so the child runs as a nested
  graph under the parent's checkpointer, exactly as agents do.

No mocks: real ``StateGraph``s, real config injection by parameter name.
"""

from typing import TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from base_harness.runtime import (
    RunSettings,
    build_root_runnable_config,
    derive_child_runnable_config,
    read_run_context,
)
from base_harness.types import AgentName, InvocationIdentifier, RunIdentifier, ThreadId


class CascadeState(TypedDict):
    observed: list[str]


async def child_node(state: CascadeState, config: RunnableConfig) -> CascadeState:
    context = read_run_context(config)

    return {
        "observed": [
            context.thread_id,
            context.run_identifier,
            context.run_settings.run_label or "",
            "/".join(context.agent_path),
            "/".join(context.invocation_path),
        ]
    }


CHILD_GRAPH = (
    StateGraph(CascadeState).add_node("child", child_node).add_edge(START, "child").compile()
)


async def parent_node(state: CascadeState, config: RunnableConfig) -> CascadeState:
    child_config = derive_child_runnable_config(
        config,
        child_agent_name=AgentName("fact_checker"),
        invocation_identifier=InvocationIdentifier("i-child"),
        recursion_limit=5,
    )

    child_result = await CHILD_GRAPH.ainvoke({"observed": []}, child_config)

    return {"observed": child_result["observed"]}


async def test_child_graph_reads_the_same_thread_and_the_extended_paths() -> None:
    parent_graph = (
        StateGraph(CascadeState)
        .add_node("parent", parent_node)
        .add_edge(START, "parent")
        .add_edge("parent", END)
        .compile(checkpointer=InMemorySaver())
    )
    root_config = build_root_runnable_config(
        thread_id=ThreadId("thread-cascade"),
        run_settings=RunSettings(run_label="cascade"),
        run_identifier=RunIdentifier("run-cascade"),
        recursion_limit=10,
    )
    supervisor_config = derive_child_runnable_config(
        root_config,
        child_agent_name=AgentName("supervisor"),
        invocation_identifier=InvocationIdentifier("i-root"),
        recursion_limit=10,
    )

    result = await parent_graph.ainvoke({"observed": []}, supervisor_config)

    assert result["observed"] == [
        "thread-cascade",
        "run-cascade",
        "cascade",
        "supervisor/fact_checker",
        "i-root/i-child",
    ]
