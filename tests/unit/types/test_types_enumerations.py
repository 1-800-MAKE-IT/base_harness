"""Unit tests for ``base_harness.types.enumerations``.

Contract under test
-------------------
- ``EffortLevel`` and ``TraceVerbosity`` have exactly the values the API and the YAML
  settings use.
- In a strict settings model a member validates from its string and dumps as one; an
  unknown value and a bare YAML ``off`` (a boolean) are rejected.
"""

import pytest
from pydantic import ValidationError

from base_harness.config import HarnessSettings, validate_settings
from base_harness.types import EffortLevel, TraceVerbosity


class RoleSettings(HarnessSettings):
    effort: EffortLevel
    trace_verbosity: TraceVerbosity


def test_values() -> None:
    assert list(EffortLevel) == ["low", "medium", "high", "xhigh", "max"]
    assert list(TraceVerbosity) == ["silent", "summary", "full"]


def test_settings_validate_from_strings_and_dump_as_strings() -> None:
    data = {"effort": "xhigh", "trace_verbosity": "full"}

    settings = validate_settings(data, RoleSettings)

    assert settings.effort is EffortLevel.XHIGH
    assert settings.model_dump(mode="json") == data


def test_unknown_values_and_yaml_off_are_rejected() -> None:
    with pytest.raises(ValidationError) as caught:
        validate_settings({"effort": "extreme", "trace_verbosity": False}, RoleSettings)

    assert [error["loc"] for error in caught.value.errors()] == [("effort",), ("trace_verbosity",)]
