"""Checkpointing: checkpointer settings and the async saver factory over LangGraph's savers.

Contract
--------
This package re-exports, from its modules:
- ``checkpointer_settings.py``: ``CheckpointerKind`` (``NONE``, ``MEMORY``, ``SQLITE``)
  and ``CheckpointerSettings`` (a required ``kind``, and ``sqlite_path``, required for
  sqlite and forbidden otherwise).
- ``checkpointer_factory.py``: ``open_checkpointer`` (an async context manager yielding
  ``None``, an ``InMemorySaver`` or an ``AsyncSqliteSaver``).

Layering: layer 2. It imports ``config``, ``langgraph``'s checkpoint packages,
``pydantic`` and the standard library only. It never imports ``observability`` or ``providers``.

Invariants: graph state holds plain JSON-like data only, so checkpoints round-trip in
every saver; nested agents inherit the parent's saver through LangGraph's subgraph
mechanism (they are compiled with ``checkpointer=None``).

This package does NOT compile graphs, read checkpoints or decide resume behaviour.
"""

from base_harness.checkpointing.checkpointer_factory import open_checkpointer
from base_harness.checkpointing.checkpointer_settings import (
    CheckpointerKind,
    CheckpointerSettings,
)

__all__ = [
    "CheckpointerKind",
    "CheckpointerSettings",
    "open_checkpointer",
]
