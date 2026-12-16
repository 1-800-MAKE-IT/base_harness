"""Unit tests for ``apply_agent_overrides`` and ``effective_max_model_calls``.

Contract under test
-------------------
- With neither ``model_identifier`` nor ``effort`` overridden, the input object itself is
  returned.
- Overridden fields replace the configured ones; every other field is kept.
- The result is re-validated: a model validator that rejects the overridden combination
  raises ``ConfigurationValidationError``, as do model settings lacking the fields.
- ``effective_max_model_calls`` returns the override when set, else the configured cap.
"""

from typing import Self

import pytest
from pydantic import Field, model_validator

from base_harness.config import HarnessSettings
from base_harness.errors import ConfigurationValidationError
from base_harness.runtime import (
    AgentRuntimeOverrides,
    apply_agent_overrides,
    effective_max_model_calls,
)
from base_harness.types import EffortLevel, ModelIdentifierField


class ExampleModelSettings(HarnessSettings):
    model_identifier: ModelIdentifierField
    effort: EffortLevel
    max_output_tokens: int = Field(default=2000, description="Output token cap.")

    @model_validator(mode="after")
    def _maximum_effort_needs_opus(self) -> Self:
        if self.effort is EffortLevel.MAX and not self.model_identifier.startswith("claude-opus"):
            raise ValueError("max effort requires an opus model")
        return self


class SettingsWithoutEffort(HarnessSettings):
    model_identifier: ModelIdentifierField


CONFIGURED = ExampleModelSettings(
    model_identifier="claude-haiku-4-5", effort=EffortLevel.LOW, max_output_tokens=900
)


def test_no_overrides_returns_the_same_object() -> None:
    assert apply_agent_overrides(CONFIGURED, AgentRuntimeOverrides(max_model_calls=3)) is CONFIGURED


def test_overridden_fields_replace_the_configured_ones() -> None:
    overrides = AgentRuntimeOverrides(model_identifier="claude-opus-5-5", effort=EffortLevel.MAX)

    result = apply_agent_overrides(CONFIGURED, overrides)

    assert result == ExampleModelSettings(
        model_identifier="claude-opus-5-5", effort=EffortLevel.MAX, max_output_tokens=900
    )
    assert CONFIGURED.effort is EffortLevel.LOW


def test_validators_run_again_on_the_overridden_settings() -> None:
    with pytest.raises(ConfigurationValidationError, match="max effort requires an opus model"):
        apply_agent_overrides(CONFIGURED, AgentRuntimeOverrides(effort=EffortLevel.MAX))


def test_settings_lacking_an_overridden_field_fail() -> None:
    settings = SettingsWithoutEffort(model_identifier="claude-opus-5-5")

    with pytest.raises(ConfigurationValidationError, match="effort"):
        apply_agent_overrides(settings, AgentRuntimeOverrides(effort=EffortLevel.HIGH))


@pytest.mark.parametrize(("override", "expected"), [(None, 25), (4, 4)])
def test_effective_max_model_calls(override: int | None, expected: int) -> None:
    overrides = AgentRuntimeOverrides(max_model_calls=override)

    assert effective_max_model_calls(25, overrides) == expected
