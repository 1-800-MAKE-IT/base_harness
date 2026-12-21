"""Checkpointer settings: which LangGraph saver a runtime opens, and the SQLite file path.

Contract
--------
Public names:
- ``CheckpointerKind(StrEnum)``: ``NONE = "none"`` (no checkpointer: every run starts
  fresh), ``MEMORY = "memory"`` (an in-process ``InMemorySaver``) and
  ``SQLITE = "sqlite"`` (an ``AsyncSqliteSaver`` on a file).
- ``CheckpointerSettings(HarnessSettings)``, strict and frozen:
  - ``kind: CheckpointerKind``, required (no kind is right for every application);
  - ``sqlite_path: Path | None``, default ``None``: required when ``kind`` is sqlite,
    ``None`` otherwise.

Errors: a ``model_validator(mode="after")`` raises ``ValueError`` (so Pydantic raises a
``ValidationError``) when ``kind`` is sqlite and ``sqlite_path`` is ``None``, or when
another kind has a path.

Invariants: a relative ``sqlite_path`` is resolved by the composition root, never here.

This module does NOT open savers (``checkpointer_factory.py`` does).
"""

from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import Field, model_validator

from base_harness.config import HarnessSettings

# ---- Kinds ----


class CheckpointerKind(StrEnum):
    """Which LangGraph checkpointer to open."""

    NONE = "none"
    MEMORY = "memory"
    SQLITE = "sqlite"


# ---- Settings ----


class CheckpointerSettings(HarnessSettings):
    """The checkpointer kind and, for SQLite only, its file."""

    kind: CheckpointerKind = Field(description="Which LangGraph saver to open.")
    sqlite_path: Path | None = Field(
        default=None,
        description="Required when kind is sqlite; None otherwise.",
    )

    @model_validator(mode="after")
    def _sqlite_path_matches_kind(self) -> Self:
        if self.kind is CheckpointerKind.SQLITE and self.sqlite_path is None:
            raise ValueError("sqlite_path is required when kind is sqlite")

        if self.kind is not CheckpointerKind.SQLITE and self.sqlite_path is not None:
            raise ValueError("sqlite_path is allowed only when kind is sqlite")

        return self
