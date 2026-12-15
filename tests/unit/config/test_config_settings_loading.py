"""Unit tests for ``base_harness.config.settings_loading.load_settings`` (YAML files).

Contract under test
-------------------
- ``load_settings`` loads YAML, interpolates the environment (injected, or
  ``os.environ`` by default; an injected empty environment is used as given),
  deep-merges overrides after interpolation, and validates.
- A ``ValidationError`` becomes ``ConfigurationValidationError`` listing each field path
  (dots and ``[index]``) and reason on its own line, naming the file, never echoing
  input values (they may be secrets interpolated from the environment), and not chained
  to the ``ValidationError`` (whose text holds the inputs).
- Missing files and variables surface as ``ConfigurationError`` subclasses naming the
  file.

In-memory text and sequences are covered in ``test_config_settings_text_and_sequences.py``
and packaged loading in ``test_config_packaged_loading.py``.
"""

from pathlib import Path
from typing import Literal

import pytest
from pydantic import Field

from base_harness.config import HarnessSettings, load_settings
from base_harness.errors import (
    ConfigurationFileNotFoundError,
    ConfigurationValidationError,
    EnvironmentVariableMissingError,
)
from base_harness.types import AgentNameField, ToolNameField

# ---- Settings models used by the tests ----


class ToolEntry(HarnessSettings):
    name: ToolNameField


class ModelEntry(HarnessSettings):
    region: str
    effort: Literal["low", "high"] = "low"
    max_output_tokens: int = Field(default=1000, gt=0)


class AgentSettings(HarnessSettings):
    name: AgentNameField
    model: ModelEntry
    tools: list[ToolEntry] = Field(default_factory=list)


AGENT_YAML = """
name: analyst
model:
  region: ${env:TEST_REGION}
  effort: low
tools:
  - name: calculator
"""


def write_yaml(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "agent.yaml"
    path.write_text(text, encoding="utf-8")
    return path


# ---- Loading ----


def test_load_settings_interpolates_and_validates(tmp_path: Path) -> None:
    path = write_yaml(tmp_path, AGENT_YAML)

    settings = load_settings(path, AgentSettings, environment={"TEST_REGION": "eu-west-1"})

    assert settings == AgentSettings(
        name="analyst",
        model=ModelEntry(region="eu-west-1"),
        tools=[ToolEntry(name="calculator")],
    )


def test_overrides_merge_after_interpolation(tmp_path: Path) -> None:
    path = write_yaml(tmp_path, AGENT_YAML)
    overrides: dict[str, object] = {"model": {"effort": "high"}, "tools": [{"name": "${env:X}"}]}

    with pytest.raises(ConfigurationValidationError):
        load_settings(path, AgentSettings, overrides=overrides, environment={"TEST_REGION": "r"})

    overrides["tools"] = []
    settings = load_settings(
        path, AgentSettings, overrides=overrides, environment={"TEST_REGION": "r"}
    )

    assert settings.model == ModelEntry(region="r", effort="high")
    assert settings.tools == []


def test_default_environment_is_os_environ(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TEST_REGION", "from-process-environment")
    path = write_yaml(tmp_path, AGENT_YAML)

    settings = load_settings(path, AgentSettings)

    assert settings.model.region == "from-process-environment"


def test_injected_empty_environment_is_not_replaced_by_os_environ(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TEST_REGION", "from-process-environment")
    path = write_yaml(tmp_path, AGENT_YAML)

    with pytest.raises(EnvironmentVariableMissingError):
        load_settings(path, AgentSettings, environment={})


def test_missing_variable_names_the_file(tmp_path: Path) -> None:
    path = write_yaml(tmp_path, AGENT_YAML)

    with pytest.raises(EnvironmentVariableMissingError) as caught:
        load_settings(path, AgentSettings, environment={})

    assert caught.value.details["source"] == str(path)
    assert caught.value.details["yaml_path"] == "model.region"


def test_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationFileNotFoundError):
        load_settings(tmp_path / "absent.yaml", AgentSettings)


# ---- Validation errors ----


def test_validation_error_lists_each_field_path(tmp_path: Path) -> None:
    text = (
        "name: Bad-Name\nmodel:\n  region: r\n  effort: extreme\n"
        "tools:\n  - name: calculator\n  - name: Not A Tool\nsurprise: 1\n"
    )
    path = write_yaml(tmp_path, text)

    with pytest.raises(ConfigurationValidationError) as caught:
        load_settings(path, AgentSettings, environment={})

    lines = caught.value.message.splitlines()
    assert lines[0] == f"Configuration in {path} is invalid:"
    assert lines[1].startswith("- name: Value error, Invalid agent name: it must start")
    assert lines[2] == "- model.effort: Input should be 'low' or 'high'"
    assert lines[3].startswith("- tools[1].name: Value error, Invalid tool name: it must")
    assert lines[4] == "- surprise: Extra inputs are not permitted"
    assert caught.value.details["field_paths"] == "name, model.effort, tools[1].name, surprise"
    assert caught.value.details["source"] == str(path)
    assert "Bad-Name" not in caught.value.message


def test_validation_error_never_echoes_input_values(tmp_path: Path) -> None:
    path = write_yaml(
        tmp_path, "name: analyst\nmodel:\n  region: r\n  max_output_tokens: ${env:S}\n"
    )

    with pytest.raises(ConfigurationValidationError) as caught:
        load_settings(path, AgentSettings, environment={"S": "secret-value-123"})

    assert "model.max_output_tokens" in caught.value.message
    assert "secret-value-123" not in caught.value.render()


def test_validation_error_is_not_chained_to_the_pydantic_error(tmp_path: Path) -> None:
    path = write_yaml(tmp_path, "name: analyst\nmodel:\n  region: r\n  effort: ${env:S}\n")

    with pytest.raises(ConfigurationValidationError) as caught:
        load_settings(path, AgentSettings, environment={"S": "secret-value-123"})

    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None
