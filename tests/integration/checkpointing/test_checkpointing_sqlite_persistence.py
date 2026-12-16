"""Integration test: SQLite checkpoints persist across two separately opened savers.

Contract under test
-------------------
- A tiny real graph, compiled with the saver from ``open_checkpointer`` (``sqlite`` on a
  ``tmp_path`` file), runs one turn on a thread built by ``build_root_runnable_config``.
- After that saver is closed, a second, separately opened saver on the same file sees
  the thread's state through ``read_latest_checkpoint_values``, and a new turn through a
  freshly compiled graph continues the stored history.
- The run identifier (a string in ``configurable``) reaches the checkpoint metadata, and
  the run settings object does not.

Everything is real: LangGraph, aiosqlite and the SQLite file. Nothing touches a network.
"""

import operator
from collections.abc import Mapping
from pathlib import Path
from typing import Annotated, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from base_harness.checkpointing import (
    CheckpointerKind,
    CheckpointerSettings,
    open_checkpointer,
    read_latest_checkpoint_values,
)
from base_harness.runtime import (
    RUN_IDENTIFIER_KEY,
    RUN_SETTINGS_KEY,
    RunSettings,
    build_root_runnable_config,
)
from base_harness.types import RunIdentifier, ThreadId

THREAD = ThreadId("thread-persisted")


class TurnState(TypedDict):
    log: Annotated[list[str], operator.add]


async def record_turn(state: TurnState) -> TurnState:
    return {"log": [f"turn {len(state['log']) + 1}"]}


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
        kind=CheckpointerKind.sqlite, sqlite_path=tmp_path / "state" / "checkpoints.sqlite"
    )
    first_config = build_root_runnable_config(
        thread_id=THREAD,
        run_settings=RunSettings(run_label="first"),
        run_identifier=RunIdentifier("run-1"),
        recursion_limit=5,
    )
    second_config = build_root_runnable_config(
        thread_id=THREAD,
        run_settings=RunSettings(run_label="second"),
        run_identifier=RunIdentifier("run-2"),
        recursion_limit=5,
    )

    async with open_checkpointer(settings) as first_saver:
        assert first_saver is not None
        first_result = await compiled_graph(first_saver).ainvoke({"log": []}, first_config)

    async with open_checkpointer(settings) as second_saver:
        assert second_saver is not None
        stored_values = await read_latest_checkpoint_values(second_saver, THREAD)
        second_result = await compiled_graph(second_saver).ainvoke({"log": []}, second_config)
        latest = await second_saver.aget_tuple(second_config)

    assert first_result["log"] == ["turn 1"]
    assert stored_values is not None
    assert stored_values["log"] == ["turn 1"]
    assert second_result["log"] == ["turn 1", "turn 2"]
    assert latest is not None
    # LangGraph copies string values of `configurable` into the metadata, not objects.
    metadata: Mapping[str, object] = latest.metadata
    assert metadata[RUN_IDENTIFIER_KEY] == "run-2"
    assert RUN_SETTINGS_KEY not in metadata
