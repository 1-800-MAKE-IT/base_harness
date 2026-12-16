"""Checkpointer settings: which LangGraph saver a runtime opens, and the SQLite file path.

Contract
--------
Public names:
- ``CheckpointerKind(StrEnum)``: ``none`` (no checkpointer: every run starts fresh),
  ``memory`` (an in-process ``InMemorySaver``) and ``sqlite`` (an ``AsyncSqliteSaver``
  on a file). Member names equal their values.
- ``CheckpointerSettings(HarnessSettings)``, strict and frozen:
  - ``kind: CheckpointerKind`` (default ``CheckpointerKind.memory``);
  - ``sqlite_path: Path | None`` (default ``None``, meaning no file: the kind is not
    ``sqlite``).
  A model validator requires ``sqlite_path`` when ``kind`` is ``sqlite`` and forbids it
  for every other kind, raising ``ValueError`` (the config pipeline reports it as a
  ``ConfigurationValidationError`` with the field path).

Invariants: these fields are the only definition of the checkpointer defaults; a
relative ``sqlite_path`` is resolved by the composition root, never here.

This module does NOT open savers (``checkpointer_factory.py`` does).
"""

from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import Field, model_validator

from base_harness.config import HarnessSettings


class CheckpointerKind(StrEnum):
    """Which LangGraph checkpointer to open."""

    none = "none"
    memory = "memory"
    sqlite = "sqlite"


class CheckpointerSettings(HarnessSettings):
    """The checkpointer kind and, for SQLite only, its file."""

    kind: CheckpointerKind = Field(
        default=CheckpointerKind.memory,
        description="none (no persistence), memory (in-process) or sqlite (a file).",
    )
    sqlite_path: Path | None = Field(
        default=None,
        description="The SQLite checkpoint file; required for sqlite, None for other kinds.",
    )

    @model_validator(mode="after")
    def _sqlite_path_matches_kind(self) -> Self:
        if self.kind is CheckpointerKind.sqlite and self.sqlite_path is None:
            raise ValueError("sqlite_path is required when kind is sqlite")

        if self.kind is not CheckpointerKind.sqlite and self.sqlite_path is not None:
            raise ValueError("sqlite_path is allowed only when kind is sqlite")

        return self
