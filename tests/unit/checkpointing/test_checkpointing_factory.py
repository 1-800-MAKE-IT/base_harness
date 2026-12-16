"""Unit tests for ``open_checkpointer`` and ``read_latest_checkpoint_values``.

Contract under test
-------------------
- ``none`` yields ``None``; ``memory`` yields a fresh ``InMemorySaver``.
- ``sqlite`` creates the parent directory, yields an ``AsyncSqliteSaver`` that works,
  and closes its connection on exit.
- An unopenable path (a directory in place of the file) raises
  ``CheckpointerUnavailableError`` with the path in ``details``.
- An exception raised by the body propagates unchanged (it is not wrapped).
- ``read_latest_checkpoint_values`` returns ``None`` for a thread with no checkpoint.

Real SQLite files in ``tmp_path``; no mocks.
"""

from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from base_harness.checkpointing import (
    CheckpointerKind,
    CheckpointerSettings,
    open_checkpointer,
    read_latest_checkpoint_values,
)
from base_harness.errors import CheckpointerUnavailableError
from base_harness.types import ThreadId


def sqlite_settings(path: Path) -> CheckpointerSettings:
    return CheckpointerSettings(kind=CheckpointerKind.sqlite, sqlite_path=path)


async def test_none_yields_no_saver() -> None:
    async with open_checkpointer(CheckpointerSettings(kind=CheckpointerKind.none)) as saver:
        assert saver is None


async def test_memory_yields_a_fresh_in_memory_saver() -> None:
    settings = CheckpointerSettings(kind=CheckpointerKind.memory)

    async with open_checkpointer(settings) as first, open_checkpointer(settings) as second:
        assert isinstance(first, InMemorySaver)
        assert first is not second


async def test_sqlite_creates_the_directory_and_closes_on_exit(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "checkpoints.sqlite"

    async with open_checkpointer(sqlite_settings(path)) as saver:
        assert isinstance(saver, AsyncSqliteSaver)
        assert await read_latest_checkpoint_values(saver, ThreadId("unknown")) is None

    assert path.is_file()
    with pytest.raises(ValueError, match="no active connection"):
        await saver.aget_tuple({"configurable": {"thread_id": "unknown", "checkpoint_ns": ""}})


async def test_unopenable_path_raises_checkpointer_unavailable(tmp_path: Path) -> None:
    directory = tmp_path / "checkpoints.sqlite"
    directory.mkdir()

    with pytest.raises(CheckpointerUnavailableError) as raised:
        async with open_checkpointer(sqlite_settings(directory)):
            pytest.fail("the body must not run")

    assert raised.value.details["sqlite_path"] == str(directory)


async def test_body_exceptions_propagate_unchanged(tmp_path: Path) -> None:
    with pytest.raises(KeyError, match="from the body"):
        async with open_checkpointer(sqlite_settings(tmp_path / "checkpoints.sqlite")):
            raise KeyError("from the body")
