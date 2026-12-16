"""Unit tests for ``open_checkpointer`` and ``read_latest_checkpoint_values``.

Contract under test
-------------------
- ``none`` yields ``None``; ``memory`` yields a fresh ``InMemorySaver``.
- ``sqlite`` creates the parent directory, sets the file up at open (its tables exist
  before any checkpoint), yields an ``AsyncSqliteSaver`` that works, and closes its
  connection on exit.
- A directory in place of the file, a file that is not a SQLite database, and a
  read-only checkpoint file each raise ``CheckpointerUnavailableError`` at open, with
  the path in ``details``.
- An exception raised by the body propagates unchanged (it is not wrapped).
- ``read_latest_checkpoint_values`` returns ``None`` for a thread with no checkpoint.

Real SQLite files in ``tmp_path``; no mocks.
"""

import sqlite3
import stat
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite import SqliteSaver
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


def table_names(path: Path) -> set[str]:
    with closing(sqlite3.connect(path)) as connection:
        rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        return {name for (name,) in rows.fetchall()}


@pytest.fixture(params=["directory", "not-a-database", "read-only-checkpoint-file"])
def unusable_path(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[Path]:
    path = tmp_path / "checkpoints.sqlite"

    match request.param:
        case "directory":
            path.mkdir()
        case "not-a-database":
            path.write_bytes(b"not a database " * 64)
        case "read-only-checkpoint-file":
            with SqliteSaver.from_conn_string(str(path)) as saver:
                saver.setup()  # the tables exist, so setup() alone writes nothing
            path.chmod(stat.S_IREAD)

    yield path

    if path.is_file():
        path.chmod(stat.S_IREAD | stat.S_IWRITE)  # let tmp_path be cleaned up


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
        assert {"checkpoints", "writes"} <= table_names(path)  # set up at open
        assert await read_latest_checkpoint_values(saver, ThreadId("unknown")) is None

    assert path.is_file()
    with pytest.raises(ValueError, match="no active connection"):
        await saver.aget_tuple({"configurable": {"thread_id": "unknown", "checkpoint_ns": ""}})


async def test_unusable_file_raises_checkpointer_unavailable_at_open(
    unusable_path: Path,
) -> None:
    with pytest.raises(CheckpointerUnavailableError) as raised:
        async with open_checkpointer(sqlite_settings(unusable_path)):
            pytest.fail("the body must not run")

    assert raised.value.details["sqlite_path"] == str(unusable_path)


async def test_body_exceptions_propagate_unchanged(tmp_path: Path) -> None:
    with pytest.raises(KeyError, match="from the body"):
        async with open_checkpointer(sqlite_settings(tmp_path / "checkpoints.sqlite")):
            raise KeyError("from the body")
