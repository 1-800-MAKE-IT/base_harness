"""Reads the latest checkpointed channel values of a thread, for tests and resume diagnostics.

Contract
--------
Public names:
- ``async read_latest_checkpoint_values(saver, thread_id, *, checkpoint_namespace="") ->
  Mapping[str, object] | None``: the channel values of the latest checkpoint of
  ``thread_id`` in ``checkpoint_namespace`` (``""`` is the root graph; a nested graph's
  namespace looks like ``"<node>:<task id>"``), as a read-only ``ImmutableMapping``
  copy, or ``None`` when that thread and namespace have no checkpoint.

Why ``saver.aget_tuple``: it reads any namespace directly and reliably, whereas
``graph.aget_state`` for a child namespace silently returns wrong data unless the parent
graph detects the child (see ``.scratch/research/langgraph-semantics.md``, Q6).

Errors: whatever the saver raises (a closed SQLite connection, for example); nothing is
translated, because this is a diagnostic helper.

Invariants: read-only; the saver and its checkpoints are never changed.

This module does NOT open savers (``checkpointer_factory.py``) and does NOT resume runs.
"""

from collections.abc import Mapping

from langgraph.checkpoint.base import BaseCheckpointSaver

from base_harness.types import ImmutableMapping, ThreadId


async def read_latest_checkpoint_values(
    saver: BaseCheckpointSaver[str],
    thread_id: ThreadId,
    *,
    checkpoint_namespace: str = "",
) -> Mapping[str, object] | None:
    """Return the latest checkpoint's channel values for the thread, or ``None``."""
    checkpoint_tuple = await saver.aget_tuple(
        {"configurable": {"thread_id": thread_id, "checkpoint_ns": checkpoint_namespace}}
    )

    if checkpoint_tuple is None:
        return None

    channel_values: Mapping[str, object] = checkpoint_tuple.checkpoint["channel_values"]

    return ImmutableMapping(channel_values)
