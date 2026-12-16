"""Unit tests for ``RunSettings``, ``AgentRuntimeOverrides`` and override targets.

Contract under test
-------------------
- ``overrides_for(target)`` combines ``default_overrides`` with the target's entry field
  by field (the target's non-``None`` fields win); a target without an entry gets
  ``default_overrides``.
- Override targets are an agent name or ``<agent name>.gate``: ``analyst`` and
  ``analyst.gate`` are accepted; ``Analyst``, ``analyst.judge`` and others are rejected.
- ``gate_override_target(name)`` is ``"<name>.gate"``.
- ``AgentRuntimeOverrides.model_identifier`` must be a neutral id and
  ``max_model_calls`` at least 1.
- ``RunSettings`` loads its defaults from an empty mapping and survives
  ``model_dump_json``, ``copy.deepcopy`` and hashing.
"""

import copy
import json

import pytest

from base_harness.config import validate_settings
from base_harness.errors import ConfigurationValidationError
from base_harness.runtime import AgentRuntimeOverrides, RunSettings, gate_override_target
from base_harness.types import AgentName, EffortLevel

SETTINGS = RunSettings(
    agent_overrides={
        "analyst": AgentRuntimeOverrides(effort=EffortLevel.HIGH),
        "analyst.gate": AgentRuntimeOverrides(model_identifier="claude-sonnet-5-5"),
    },
    default_overrides=AgentRuntimeOverrides(
        model_identifier="claude-opus-5-5", effort=EffortLevel.LOW, max_model_calls=5
    ),
    run_label="nightly",
    tags=("sales",),
)


def test_target_fields_win_over_defaults_field_by_field() -> None:
    assert SETTINGS.overrides_for("analyst") == AgentRuntimeOverrides(
        model_identifier="claude-opus-5-5", effort=EffortLevel.HIGH, max_model_calls=5
    )
    assert SETTINGS.overrides_for("analyst.gate") == AgentRuntimeOverrides(
        model_identifier="claude-sonnet-5-5", effort=EffortLevel.LOW, max_model_calls=5
    )


def test_target_without_entry_gets_the_defaults() -> None:
    assert SETTINGS.overrides_for("reporter") == SETTINGS.default_overrides


@pytest.mark.parametrize("target", ["analyst", "analyst.gate", "a", "fact_checker_2.gate"])
def test_valid_override_targets_are_accepted(target: str) -> None:
    settings = validate_settings(
        {"agent_overrides": {target: {"effort": "high"}}}, RunSettings, source_description="t"
    )

    assert settings.overrides_for(target).effort is EffortLevel.HIGH


@pytest.mark.parametrize(
    "target", ["Analyst", "analyst.judge", "analyst.gate.gate", "2analyst", "", "analyst.Gate"]
)
def test_invalid_override_targets_are_rejected(target: str) -> None:
    with pytest.raises(ConfigurationValidationError, match="Invalid override target"):
        validate_settings({"agent_overrides": {target: {}}}, RunSettings, source_description="test")


def test_gate_override_target_names_the_gate() -> None:
    assert gate_override_target(AgentName("analyst")) == "analyst.gate"


@pytest.mark.parametrize(
    ("data", "field_name"),
    [
        ({"model_identifier": "anthropic.claude-opus-5-5"}, "model_identifier"),
        ({"max_model_calls": 0}, "max_model_calls"),
    ],
)
def test_override_fields_fail_fast(data: dict[str, object], field_name: str) -> None:
    with pytest.raises(ConfigurationValidationError, match=field_name):
        validate_settings(data, AgentRuntimeOverrides, source_description="test")


def test_defaults_load_from_an_empty_mapping() -> None:
    settings = validate_settings({}, RunSettings, source_description="test")

    assert settings == RunSettings(
        agent_overrides={},
        default_overrides=AgentRuntimeOverrides(),
        run_label=None,
        tags=(),
    )
    assert settings.overrides_for("analyst") == AgentRuntimeOverrides()


def test_survives_json_round_trip_deepcopy_and_hashing() -> None:
    reloaded = validate_settings(
        json.loads(SETTINGS.model_dump_json()), RunSettings, source_description="test"
    )

    assert reloaded == SETTINGS
    assert copy.deepcopy(SETTINGS) == SETTINGS
    assert hash(reloaded) == hash(SETTINGS)
    assert {SETTINGS: "usable as a key"}[reloaded] == "usable as a key"
