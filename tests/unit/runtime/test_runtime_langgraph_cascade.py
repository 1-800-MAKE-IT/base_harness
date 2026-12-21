"""A real LangGraph check of the RunnableConfig cascade through a nested graph.

Contract under test
-------------------
- The root config from ``build_root_runnable_config`` is derived for the outer agent
  with ``child_runnable_config``, and the outer graph runs with it.
- The outer node derives a child config from the config LangGraph gives it and invokes a
  compiled inner graph with it.
- The inner node's ``read_run_context(config)`` sees the same ``thread_id`` and the agent
  path extended by both agents.
- The outer graph runs with a real ``InMemorySaver``, so the inner graph runs as a nested
  graph under the outer checkpointer, exactly as agents do.

No mocks: real ``StateGraph``s and real config injection by parameter name.
"""

from typing import TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph

from base_harness.runtime import (
    RunBudgetSettings,
    RunSettings,
    build_root_runnable_config,
    child_runnable_config,
    read_run_context,
)
from base_harness.types import AgentName, ThreadId


class CascadeState(TypedDict):
    observed: list[str]


# ---- Inner graph ----


async def inner_node(state: CascadeState, config: RunnableConfig) -> CascadeState:
    context = read_run_context(config)

    return {"observed": [context.thread_id, "/".join(context.agent_path)]}


INNER_GRAPH = (
    StateGraph(CascadeState).add_node("inner", inner_node).add_edge(START, "inner").compile()
)


# ---- Outer graph ----


async def outer_node(state: CascadeState, config: RunnableConfig) -> CascadeState:
    inner_config = child_runnable_config(
        config, agent_name=AgentName("fact_checker"), recursion_limit=5
    )

    inner_result = await INNER_GRAPH.ainvoke({"observed": []}, inner_config)

    return {"observed": inner_result["observed"]}


async def test_inner_graph_sees_the_same_thread_and_the_extended_path() -> None:
    outer_graph = (
        StateGraph(CascadeState)
        .add_node("outer", outer_node)
        .add_edge(START, "outer")
        .add_edge("outer", END)
        .compile(checkpointer=InMemorySaver())
    )
    root_config = build_root_runnable_config(
        thread_id=ThreadId("thread-cascade"),
        run_settings=RunSettings(),
        budget_settings=RunBudgetSettings(),
        recursion_limit=10,
    )
    supervisor_config = child_runnable_config(
        root_config, agent_name=AgentName("supervisor"), recursion_limit=10
    )

    result = await outer_graph.ainvoke({"observed": []}, supervisor_config)

    assert result["observed"] == ["thread-cascade", "supervisor/fact_checker"]
