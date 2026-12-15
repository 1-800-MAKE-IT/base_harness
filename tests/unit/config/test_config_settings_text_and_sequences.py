"""Unit tests for the in-memory settings loaders in ``base_harness.config.settings_loading``.

Contract under test
-------------------
- ``parse_settings_text`` parses YAML text (such as frontmatter), interpolates the
  injected environment and validates; failures name the given source description.
- ``validate_settings`` reports a root-level (model validator) failure as ``<root>``,
  as a ``ConfigurationValidationError`` (a ``ConfigurationError``).
- ``validate_settings_sequence`` returns a tuple of validated items, and on failure one
  error lists every failing item's problems, each path prefixed with ``[index]``.

File loading, overrides and field-path formatting are covered in
``test_config_settings_loading.py``.
"""

import pytest
from pydantic import model_validator

from base_harness.config import (
    HarnessSettings,
    parse_settings_text,
    validate_settings,
    validate_settings_sequence,
)
from base_harness.errors import ConfigurationError, ConfigurationValidationError
from base_harness.types import ToolNameField

# ---- Settings models used by the tests ----


class ToolEntry(HarnessSettings):
    name: ToolNameField


class FrontmatterSettings(HarnessSettings):
    name: str
    region: str


class OrderedRange(HarnessSettings):
    low: int
    high: int

    @model_validator(mode="after")
    def check_order(self) -> "OrderedRange":
        if self.low > self.high:
            raise ValueError("low must not exceed high")
        return self


# ---- Text ----


def test_parse_settings_text_interpolates_and_validates() -> None:
    settings = parse_settings_text(
        "name: analyst\nregion: ${env:TEST_REGION}\n",
        FrontmatterSettings,
        source_description="frontmatter",
        environment={"TEST_REGION": "x"},
    )

    assert settings == FrontmatterSettings(name="analyst", region="x")


def test_parse_settings_text_names_its_source() -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        parse_settings_text(
            "name: analyst\n", FrontmatterSettings, source_description="frontmatter of a.md"
        )

    assert caught.value.message.splitlines() == [
        "Configuration in frontmatter of a.md is invalid:",
        "- region: Field required",
    ]


# ---- Root-level failures ----


def test_root_level_failure_uses_root_path() -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        validate_settings({"low": 5, "high": 1}, OrderedRange, source_description="range data")

    assert caught.value.message == (
        "Configuration in range data is invalid:\n- <root>: Value error, low must not exceed high"
    )
    assert isinstance(caught.value, ConfigurationError)


# ---- Sequences ----


def test_validate_settings_sequence_returns_tuple() -> None:
    items: list[object] = [{"name": "calculator"}, {"name": "files"}]

    validated = validate_settings_sequence(items, ToolEntry, source_description="tools")

    assert validated == (ToolEntry(name="calculator"), ToolEntry(name="files"))


def test_validate_settings_sequence_reports_every_failing_index() -> None:
    items: list[object] = [{"name": "calculator"}, {"name": "Bad"}, "not a mapping", {}]

    with pytest.raises(ConfigurationValidationError) as caught:
        validate_settings_sequence(items, ToolEntry, source_description="dataset.yaml")

    assert caught.value.details["field_paths"] == "[1].name, [2], [3].name"
    lines = caught.value.message.splitlines()
    assert lines[0] == "Configuration in dataset.yaml is invalid:"
    assert lines[1].startswith("- [1].name: Value error, Invalid tool name: it must start")
    assert lines[2].startswith("- [2]: Input should be a valid dictionary")
    assert lines[3] == "- [3].name: Field required"
