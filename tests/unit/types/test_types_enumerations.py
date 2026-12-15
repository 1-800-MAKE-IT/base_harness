"""Unit tests for ``base_harness.types.enumerations``.

Contract under test
-------------------
- ``EffortLevel`` has exactly the values ``low``, ``medium``, ``high``, ``xhigh`` and
  ``max``; ``TraceVerbosity`` has exactly ``silent``, ``summary`` and ``full``.
- Member names are the upper-cased values.
- Members are plain strings: they compare equal to their values, validate from JSON
  strings inside strict settings models (``validate_settings``), reject unknown values
  and a bare YAML ``off`` (a boolean), and dump as strings.
- ``base_harness.types`` re-exports the single definition of each.

The settings model used here is a local ``HarnessSettings`` subclass.
"""

import pytest
from pydantic import Field, ValidationError

import base_harness.types as types_package
from base_harness.config import HarnessSettings, validate_settings
from base_harness.errors import ConfigurationValidationError
from base_harness.types import EffortLevel, TraceVerbosity
from base_harness.types import enumerations as enumerations_module


class RoleSettings(HarnessSettings):
    effort: EffortLevel
    trace_verbosity: TraceVerbosity = Field(
        default=TraceVerbosity.SUMMARY, description="How much the trace logs show."
    )


def test_effort_level_values() -> None:
    assert [member.value for member in EffortLevel] == ["low", "medium", "high", "xhigh", "max"]


def test_trace_verbosity_values() -> None:
    assert [member.value for member in TraceVerbosity] == ["silent", "summary", "full"]


@pytest.mark.parametrize("enumeration", [EffortLevel, TraceVerbosity])
def test_member_names_are_upper_cased_values(
    enumeration: type[EffortLevel | TraceVerbosity],
) -> None:
    for member in enumeration:
        assert member.name == member.value.upper()


def test_members_are_plain_strings() -> None:
    effort_as_text: str = EffortLevel.XHIGH

    assert effort_as_text == "xhigh"
    assert EffortLevel("xhigh") is EffortLevel.XHIGH
    assert f"{TraceVerbosity.FULL}" == "full"


def test_settings_validate_from_strings_and_dump_as_strings() -> None:
    data = {"effort": "xhigh", "trace_verbosity": "full"}

    settings = validate_settings(data, RoleSettings, source_description="role.yaml")

    assert settings.effort is EffortLevel.XHIGH
    assert settings.trace_verbosity is TraceVerbosity.FULL
    assert settings.model_dump(mode="json") == {"effort": "xhigh", "trace_verbosity": "full"}


def test_unknown_values_are_rejected() -> None:
    with pytest.raises(ValidationError) as caught:
        RoleSettings.model_validate({"effort": "extreme", "trace_verbosity": "loud"})

    assert [error["loc"] for error in caught.value.errors()] == [("effort",), ("trace_verbosity",)]


def test_yaml_off_is_a_boolean_and_fails_strictly() -> None:
    data = {"effort": "low", "trace_verbosity": False}

    with pytest.raises(ConfigurationValidationError) as caught:
        validate_settings(data, RoleSettings, source_description="role.yaml")

    assert caught.value.details["field_paths"] == "trace_verbosity"


def test_package_reexports_the_single_definition() -> None:
    assert types_package.EffortLevel is enumerations_module.EffortLevel
    assert types_package.TraceVerbosity is enumerations_module.TraceVerbosity
