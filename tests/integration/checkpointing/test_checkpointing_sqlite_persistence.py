"""Integration test: SQLite checkpoints persist across two separately opened savers.

Contract under test
-------------------
- A tiny real graph, compiled with the saver from ``open_checkpointer`` (sqlite on a
  ``tmp_path`` file), runs once on a thread whose config comes from
  ``build_root_runnable_config``, so the run context travels through a checkpointed run.
- After that saver is closed, a second, separately opened saver on the same file reads
  the thread's values back through ``graph.aget_state(config)``.

Everything is real: LangGraph, aiosqlite and the SQLite file. Nothing touches a network.
"""

from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from base_harness.checkpointing import CheckpointerKind, CheckpointerSettings, open_checkpointer
from base_harness.runtime import RunBudgetSettings, RunSettings, build_root_runnable_config
from base_harness.types import ThreadId


class TurnState(TypedDict):
    log: list[str]


async def record_turn(state: TurnState) -> TurnState:
    return {"log": [*state["log"], "turn 1"]}


def compiled_graph(
    saver: BaseCheckpointSaver[str],
) -> CompiledStateGraph[TurnState, None, TurnState, TurnState]:
    graph = StateGraph(TurnState).add_node("record_turn", record_turn)

    return (
        graph.add_edge(START, "record_turn")
        .add_edge("record_turn", END)
        .compile(checkpointer=saver)
    )


async def test_state_survives_reopening_the_sqlite_file(tmp_path: Path) -> None:
    settings = CheckpointerSettings(
        kind=CheckpointerKind.SQLITE, sqlite_path=tmp_path / "checkpoints.sqlite"
    )
    config = build_root_runnable_config(
        thread_id=ThreadId("thread-persisted"),
        run_settings=RunSettings(),
        budget_settings=RunBudgetSettings(),
        recursion_limit=5,
    )

    async with open_checkpointer(settings) as first_saver:
        assert first_saver is not None
        await compiled_graph(first_saver).ainvoke({"log": []}, config)

    async with open_checkpointer(settings) as second_saver:
        assert second_saver is not None
        snapshot = await compiled_graph(second_saver).aget_state(config)

    assert snapshot.values == {"log": ["turn 1"]}
