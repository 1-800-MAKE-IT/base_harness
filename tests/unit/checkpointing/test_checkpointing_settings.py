"""Unit tests for ``CheckpointerSettings`` and ``CheckpointerKind``.

Contract under test
-------------------
- The default kind is ``memory``, with no ``sqlite_path``.
- ``sqlite`` with a ``sqlite_path`` is valid (the YAML string becomes a ``Path``).
- The validator requires ``sqlite_path`` for ``sqlite`` and forbids it for ``memory``
  and ``none``, each failure a ``ConfigurationValidationError`` stating the rule.
- An unknown kind is rejected.
"""

from pathlib import Path

import pytest

from base_harness.checkpointing import CheckpointerKind, CheckpointerSettings
from base_harness.config import validate_settings
from base_harness.errors import ConfigurationValidationError


def loaded(data: dict[str, object]) -> CheckpointerSettings:
    return validate_settings(data, CheckpointerSettings, source_description="test")


def test_default_is_memory_without_a_path() -> None:
    assert loaded({}) == CheckpointerSettings(kind=CheckpointerKind.memory, sqlite_path=None)


def test_sqlite_with_a_path_is_valid() -> None:
    settings = loaded({"kind": "sqlite", "sqlite_path": "state/checkpoints.sqlite"})

    assert settings.kind is CheckpointerKind.sqlite
    assert settings.sqlite_path == Path("state/checkpoints.sqlite")


@pytest.mark.parametrize(
    ("data", "rule"),
    [
        ({"kind": "sqlite"}, "sqlite_path is required when kind is sqlite"),
        ({"kind": "memory", "sqlite_path": "x.sqlite"}, "allowed only when kind is sqlite"),
        ({"kind": "none", "sqlite_path": "x.sqlite"}, "allowed only when kind is sqlite"),
    ],
)
def test_sqlite_path_must_match_the_kind(data: dict[str, object], rule: str) -> None:
    with pytest.raises(ConfigurationValidationError, match=rule):
        loaded(data)


def test_unknown_kind_is_rejected() -> None:
    with pytest.raises(ConfigurationValidationError, match="kind"):
        loaded({"kind": "postgres"})
