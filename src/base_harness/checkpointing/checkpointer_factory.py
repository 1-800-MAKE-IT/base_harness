"""Opens the configured LangGraph checkpointer as an async context manager.

Contract
--------
Public names:
- ``open_checkpointer(settings: CheckpointerSettings) ->
  AsyncIterator[BaseCheckpointSaver[str] | None]`` (an ``@asynccontextmanager``):
  - ``NONE`` yields ``None``;
  - ``MEMORY`` yields a new ``langgraph.checkpoint.memory.InMemorySaver()``;
  - ``SQLITE`` creates the file's parent folder, enters
    ``AsyncSqliteSaver.from_conn_string(str(settings.sqlite_path))``, yields its saver, and
    closes the connection on exit. The saver creates its tables on first use.

Errors: none of its own. There is no write probe and no error wrapping: a bad path
raises the library's own exception (``aiosqlite`` or ``sqlite3``). Exceptions raised by
the body propagate unchanged.

Invariants: async-only (``AsyncSqliteSaver`` must be used inside a running event loop);
one saver per ``async with`` scope. The file is trusted: LangGraph can rebuild Python objects
from it, so open only checkpoint files this application wrote.

This module does NOT decide which graphs use the saver (composition roots do) and does
NOT read checkpoints (callers use LangGraph's own ``graph.aget_state``).
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from base_harness.checkpointing.checkpointer_settings import CheckpointerKind, CheckpointerSettings

# ---- Factory ----


@asynccontextmanager
async def open_checkpointer(
    settings: CheckpointerSettings,
) -> AsyncIterator[BaseCheckpointSaver[str] | None]:
    """Yield the saver for ``settings.kind`` (``None`` for ``NONE``), closing it on exit."""
    if settings.kind is CheckpointerKind.NONE:
        yield None
        return

    if settings.kind is CheckpointerKind.MEMORY:
        yield InMemorySaver()
        return

    assert settings.sqlite_path is not None  # the settings model guarantees it
    settings.sqlite_path.parent.mkdir(parents=True, exist_ok=True)

    async with AsyncSqliteSaver.from_conn_string(str(settings.sqlite_path)) as saver:
        yield saver
