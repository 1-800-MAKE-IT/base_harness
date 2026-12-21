"""Unit tests for ``CheckpointerSettings``.

Contract under test
-------------------
- The model validator requires ``sqlite_path`` when ``kind`` is sqlite.
- It forbids ``sqlite_path`` for the other kinds, shown with memory.
- Each failure is a ``ValueError`` inside the validator, so building the model raises
  Pydantic's ``ValidationError`` stating the rule.
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from base_harness.checkpointing import CheckpointerKind, CheckpointerSettings


def test_sqlite_without_a_path_raises() -> None:
    with pytest.raises(ValidationError, match="sqlite_path is required when kind is sqlite"):
        CheckpointerSettings(kind=CheckpointerKind.SQLITE)


def test_memory_with_a_path_raises() -> None:
    with pytest.raises(ValidationError, match="sqlite_path is allowed only when kind is sqlite"):
        CheckpointerSettings(kind=CheckpointerKind.MEMORY, sqlite_path=Path("checkpoints.sqlite"))
