"""Unit tests for load-and-crash settings loading (``config/settings_loading.py``).

Contract under test
-------------------
- A valid YAML file loads through ``load_settings`` into a frozen model; strict JSON
  mode turns a string into an enum member and a list into a tuple.
- ``HarnessSettings`` and ``HarnessDataModel`` alike are frozen, reject an unknown key and a
  loosely typed value, and never print the rejected value: it may be a secret.
- ``"3"`` for an int field raises the raw ``pydantic.ValidationError`` (strict mode).
- A missing file raises the raw ``FileNotFoundError``.
- A packaged YAML resource loads through ``load_packaged_settings``.

Every test reads real files under ``tmp_path``. The packaged resource lives in a small
fixture package that the test puts on ``sys.path``.
"""

from pathlib import Path

import pytest
from pydantic import BaseModel, ValidationError

from base_harness.config import (
    HarnessDataModel,
    HarnessSettings,
    load_packaged_settings,
    load_settings,
)
from base_harness.types import EffortLevel

VALID_YAML = "name: analyst é\neffort: high\ntools: [search, sql]\nretries: 2\n"

FIXTURE_PACKAGE_NAME = "core_settings_loading_fixture_package"


class AgentSettings(HarnessSettings):
    name: str
    effort: EffortLevel
    tools: tuple[str, ...]
    retries: int


EXPECTED_SETTINGS = AgentSettings(
    name="analyst é",
    effort=EffortLevel.HIGH,
    tools=("search", "sql"),
    retries=2,
)


# ---- Helpers ----


def write_settings(tmp_path: Path, text: str) -> Path:
    """Write ``text`` to ``agent.yaml`` under ``tmp_path`` and return the path."""
    path = tmp_path / "agent.yaml"
    path.write_text(text, encoding="utf-8")

    return path


# ---- Loading a file ----


def test_a_valid_file_loads_into_a_frozen_model(tmp_path: Path) -> None:
    settings = load_settings(write_settings(tmp_path, VALID_YAML), AgentSettings)

    assert settings == EXPECTED_SETTINGS
    assert settings.effort is EffortLevel.HIGH
    assert type(settings.tools) is tuple


@pytest.mark.parametrize("base", [HarnessSettings, HarnessDataModel])
def test_both_bases_are_strict_frozen_and_closed(base: type[BaseModel]) -> None:
    class Record(base):  # type: ignore[valid-type, misc]  # the base is the parameter
        retries: int

    record = Record(retries=2)

    with pytest.raises(ValidationError, match="frozen"):
        record.retries = 3
    with pytest.raises(ValidationError, match="colour"):
        Record(retries=2, colour="blue")
    with pytest.raises(ValidationError, match="retries") as caught:
        Record(retries="sk-CANARY")

    assert "CANARY" not in str(caught.value)


def test_a_wrong_value_in_a_file_raises_the_raw_validation_error(tmp_path: Path) -> None:
    path = write_settings(tmp_path, VALID_YAML.replace("retries: 2", "retries: '3'"))

    with pytest.raises(ValidationError) as caught:
        load_settings(path, AgentSettings)

    assert caught.value.errors()[0]["loc"] == ("retries",)


def test_a_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_settings(tmp_path / "absent.yaml", AgentSettings)


# ---- Loading a packaged resource ----


def test_a_packaged_resource_loads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    package_directory = tmp_path / FIXTURE_PACKAGE_NAME
    package_directory.mkdir()
    (package_directory / "__init__.py").write_text('"""Fixture package."""\n', encoding="utf-8")
    (package_directory / "agent.yaml").write_text(VALID_YAML, encoding="utf-8")

    monkeypatch.syspath_prepend(str(tmp_path))

    settings = load_packaged_settings(FIXTURE_PACKAGE_NAME, "agent.yaml", AgentSettings)

    assert settings == EXPECTED_SETTINGS
