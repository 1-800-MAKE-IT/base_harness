"""Checkpointing: checkpointer settings, the async saver factory and checkpoint inspection.

Contract
--------
This package re-exports, from its modules:
- ``checkpointer_settings.py``: ``CheckpointerKind`` (``none``, ``memory``, ``sqlite``)
  and ``CheckpointerSettings`` (``kind``, ``sqlite_path``, with the path required for
  ``sqlite`` and forbidden otherwise).
- ``checkpointer_factory.py``: ``open_checkpointer`` (an async context manager yielding
  ``None``, an ``InMemorySaver`` or an ``AsyncSqliteSaver``).
- ``checkpoint_inspection.py``: ``read_latest_checkpoint_values`` (via
  ``saver.aget_tuple``).

Layering: layer 2. It imports ``errors``, ``types``, ``config`` and ``langgraph``'s
checkpoint packages.

Invariants: graph state holds plain JSON-like data only, so checkpoints round-trip in
every saver; nested agents inherit the parent's saver through LangGraph's subgraph
mechanism (they are compiled with ``checkpointer=None``).

This package does NOT compile graphs and does NOT decide resume behaviour.
"""

from base_harness.checkpointing.checkpoint_inspection import read_latest_checkpoint_values
from base_harness.checkpointing.checkpointer_factory import open_checkpointer
from base_harness.checkpointing.checkpointer_settings import (
    CheckpointerKind,
    CheckpointerSettings,
)

__all__ = [
    "CheckpointerKind",
    "CheckpointerSettings",
    "open_checkpointer",
    "read_latest_checkpoint_values",
]
