"""Unit tests for the rigid settings pipeline: ``load_settings`` and ``validate_settings``.

Contract under test
-------------------
- ``load_settings(path, model_type)`` reads UTF-8, parses strictly and validates in
  strict JSON mode. Lossless forms are accepted: an array for a tuple, a string for an
  enum member or a ``Path``, an int for a float, a JSON object for a nested model or a
  ``FrozenMapping``. A missing key takes the default declared on the model.
- Strict failures raise ``ConfigurationValidationError`` naming the field path: a string
  for an int, a string for a bool, a float for an int, a bool for a string, a string for
  a tuple, an unknown key and a missing required key. All failures are listed at once,
  and the ``ValidationError`` is not chained.
- A missing file raises ``ConfigurationFileNotFoundError``, a directory raises plain
  ``ConfigurationError``, non-UTF-8 bytes raise ``ConfigurationParseError``.
- ``validate_settings`` applies the same rule to parsed data, strict even for a model
  type that is not strict itself: a frozen mapping and
  ``StrEnum`` members are JSON-compatible; a date, a set, a ``Path`` or a model instance
  raises ``ConfigurationParseError`` naming the field path.
"""

from datetime import date
from pathlib import Path

import pytest
from pydantic import BaseModel, Field

from base_harness.config import (
    FrozenMapping,
    HarnessSettings,
    ImmutableMapping,
    load_settings,
    validate_settings,
)
from base_harness.errors import (
    ConfigurationError,
    ConfigurationFileNotFoundError,
    ConfigurationParseError,
    ConfigurationValidationError,
)
from base_harness.types import EffortLevel


class LimitSettings(HarnessSettings):
    calls: int


class AgentSettings(HarnessSettings):
    name: str
    retries: int = Field(default=2, description="Retries after the first attempt.")
    enabled: bool = Field(default=True, description="Whether the agent runs.")
    effort: EffortLevel = Field(default=EffortLevel.LOW, description="Model effort.")
    temperature: float = Field(default=1.0, description="Sampling temperature.")
    tools: tuple[str, ...] = Field(default=(), description="Tool names; none by default.")
    workspace: Path | None = Field(default=None, description="None means no workspace.")
    limits: LimitSettings | None = Field(default=None, description="None means no limits.")
    labels: FrozenMapping[str, str] = Field(default=ImmutableMapping(), description="Tags.")


def write_settings(tmp_path: Path, text: str) -> Path:
    """Write ``text`` to ``agent.yaml`` under ``tmp_path`` and return the path."""
    path = tmp_path / "agent.yaml"
    path.write_text(text, encoding="utf-8")
    return path


# ---- Accepted forms ----


def test_lossless_forms_and_declared_defaults_are_accepted(tmp_path: Path) -> None:
    text = (
        "name: analyst\neffort: high\ntemperature: 0\ntools: [search, sql]\n"
        "workspace: data/work\nlimits: {calls: 3}\nlabels: {team: sales}\n"
    )

    settings = load_settings(write_settings(tmp_path, text), AgentSettings)

    assert settings == AgentSettings(
        name="analyst",
        effort=EffortLevel.HIGH,
        temperature=0.0,
        tools=("search", "sql"),
        workspace=Path("data/work"),
        limits=LimitSettings(calls=3),
        labels={"team": "sales"},
    )
    assert (settings.retries, settings.enabled) == (2, True)
    assert type(settings.temperature) is float


# ---- Strict failures ----


@pytest.mark.parametrize(
    ("text", "field_path"),
    [
        ("name: a\nretries: '3'\n", "retries"),
        ("name: a\nenabled: 'true'\n", "enabled"),
        ("name: a\nretries: 3.0\n", "retries"),
        ("name: true\n", "name"),
        ("name: a\ntools: search\n", "tools"),
        ("name: a\nlimits: {calls: '3'}\n", "limits.calls"),
        ("name: a\nretires: 3\n", "retires"),
        ("retries: 3\n", "name"),
    ],
)
def test_strict_failures_name_the_field(tmp_path: Path, text: str, field_path: str) -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        load_settings(write_settings(tmp_path, text), AgentSettings)

    assert caught.value.details["field_paths"] == field_path
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None


def test_every_failure_is_listed_at_once(tmp_path: Path) -> None:
    path = write_settings(tmp_path, "retries: '3'\neffort: extreme\n")

    with pytest.raises(ConfigurationValidationError) as caught:
        load_settings(path, AgentSettings)

    assert caught.value.message.splitlines() == [
        f"Configuration in {path} is invalid:",
        "- name: Field required",
        "- retries: Input should be a valid integer",
        "- effort: Input should be 'low', 'medium', 'high', 'xhigh' or 'max'",
    ]


# ---- Reading the file ----


def test_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationFileNotFoundError) as caught:
        load_settings(tmp_path / "absent.yaml", AgentSettings)

    assert caught.value.details["source"] == str(tmp_path / "absent.yaml")


def test_unreadable_path_raises_configuration_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError) as caught:
        load_settings(tmp_path, AgentSettings)

    assert type(caught.value) is ConfigurationError


def test_non_utf8_file_raises_parse_error(tmp_path: Path) -> None:
    path = tmp_path / "agent.yaml"
    path.write_bytes(b"name: caf\xe9\n")

    with pytest.raises(ConfigurationParseError, match="not valid UTF-8"):
        load_settings(path, AgentSettings)


# ---- Already-parsed data ----


class LenientModel(BaseModel):
    count: int


def test_validation_is_strict_for_any_model_type() -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        validate_settings({"count": "3"}, LenientModel, source_description="code")

    assert caught.value.details["field_paths"] == "count"


def test_frozen_mappings_and_enum_members_are_json_compatible() -> None:
    data = ImmutableMapping({"name": "analyst", "effort": EffortLevel.MAX, "tools": ("a",)})

    settings = validate_settings(data, AgentSettings, source_description="code")

    assert (settings.effort, settings.tools) == (EffortLevel.MAX, ("a",))


@pytest.mark.parametrize(
    ("value", "type_name"),
    [
        (date(2024, 1, 1), "date"),
        ({"a"}, "set"),
        (Path("data"), Path("data").__class__.__name__),
        (LimitSettings(calls=1), "LimitSettings"),
    ],
)
def test_json_incompatible_values_are_rejected(value: object, type_name: str) -> None:
    data = {"name": "analyst", "labels": {"since": value}}

    with pytest.raises(ConfigurationParseError) as caught:
        validate_settings(data, AgentSettings, source_description="code")

    assert caught.value.details["field_path"] == "labels.since"
    assert f"a value of type {type_name}" in caught.value.message
