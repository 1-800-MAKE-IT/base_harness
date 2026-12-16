"""Opens the configured LangGraph checkpointer as an async context manager.

Contract
--------
Public names:
- ``open_checkpointer(settings: CheckpointerSettings) ->
  AbstractAsyncContextManager[BaseCheckpointSaver[str] | None]`` (an
  ``@asynccontextmanager``):
  - ``none`` yields ``None``;
  - ``memory`` yields a new ``langgraph.checkpoint.memory.InMemorySaver()``;
  - ``sqlite`` creates the parent directory of ``sqlite_path``, opens
    ``AsyncSqliteSaver.from_conn_string(str(sqlite_path))``, runs its ``setup()`` (so a
    file that cannot be opened or written fails here, not on the first checkpoint), yields
    it, and closes the connection on exit, also when the body raises.

Errors: ``CheckpointerUnavailableError`` (with ``sqlite_path`` in ``details``) when the
directory cannot be created or the SQLite file cannot be opened or set up. Exceptions
raised by the body propagate unchanged.

Invariants: async-only (``AsyncSqliteSaver`` must be built inside a running event loop,
and its sync methods fail on the loop thread); one saver per ``async with`` scope.

This module does NOT decide which graphs use the saver (composition roots do) and does
NOT read checkpoints (``checkpoint_inspection.py``).
"""

import sqlite3
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from base_harness.checkpointing.checkpointer_settings import CheckpointerKind, CheckpointerSettings
from base_harness.errors import CheckpointerUnavailableError

# ---- Factory ----


@asynccontextmanager
async def open_checkpointer(
    settings: CheckpointerSettings,
) -> AsyncIterator[BaseCheckpointSaver[str] | None]:
    """Yield the saver for ``settings.kind`` (``None`` for ``none``), closing it on exit.

    Raises:
        CheckpointerUnavailableError: The SQLite checkpoint file cannot be opened.
    """
    if settings.kind is CheckpointerKind.none:
        yield None
        return

    if settings.kind is CheckpointerKind.memory:
        yield InMemorySaver()
        return

    if settings.sqlite_path is None:
        # Unreachable for validated settings: the model validator requires the path.
        raise CheckpointerUnavailableError(
            "The sqlite checkpointer has no sqlite_path.",
            hint="Set `sqlite_path` in the checkpointer settings when `kind` is sqlite.",
        )

    async with _opened_sqlite_saver(settings.sqlite_path) as saver:
        yield saver


# ---- SQLite ----


@asynccontextmanager
async def _opened_sqlite_saver(sqlite_path: Path) -> AsyncIterator[AsyncSqliteSaver]:
    """Open, set up and finally close an ``AsyncSqliteSaver`` on ``sqlite_path``."""
    async with AsyncExitStack() as exit_stack:
        try:
            sqlite_path.parent.mkdir(parents=True, exist_ok=True)
            saver = await exit_stack.enter_async_context(
                AsyncSqliteSaver.from_conn_string(str(sqlite_path))
            )
            await saver.setup()
        except (OSError, sqlite3.Error) as error:
            raise CheckpointerUnavailableError(
                f"The SQLite checkpoint file cannot be opened: {error}",
                details={"sqlite_path": str(sqlite_path)},
            ) from error

        yield saver
