"""Errors raised while opening LangGraph checkpointers.

Contract
--------
Public names (all ``HarnessError`` subclasses; each sets only ``error_code`` and
``default_hint``):
- ``CheckpointError``: the base of this area (code ``checkpoint.error``).
- ``CheckpointerUnavailableError``: the SQLite checkpoint file or its directory cannot be
  opened.

The raisers live in ``base_harness.checkpointing``; they put the SQLite path in
``details``.

Invariants:
- Like every error module, the classes here set only ``error_code`` and
  ``default_hint`` and never override ``__init__``.

This module does NOT open checkpointers.
"""

from base_harness.errors.base_error import HarnessError
from base_harness.errors.error_codes import ErrorCode

# ---- Area base ----


class CheckpointError(HarnessError):
    """A checkpointer could not be used."""

    error_code = ErrorCode.CHECKPOINT_ERROR
    default_hint = "Check the checkpointer settings (kind and sqlite_path)."


# ---- Checkpointer access ----


class CheckpointerUnavailableError(CheckpointError):
    """The SQLite checkpoint file or its directory cannot be opened."""

    error_code = ErrorCode.CHECKPOINT_CHECKPOINTER_UNAVAILABLE
    default_hint = "Check that the directory of `sqlite_path` exists and is writable."
