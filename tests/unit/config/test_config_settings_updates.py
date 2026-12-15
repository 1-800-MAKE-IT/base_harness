"""Unit tests for ``base_harness.config.updated_settings`` (top-level field replacement).

Contract under test
-------------------
- A change replaces its top-level field wholesale: a nested model given as a mapping is
  rebuilt from that mapping alone (its unnamed fields take their declared defaults, not
  the old values), and a mapping field becomes exactly the given mapping.
- Unchanged fields keep their values exactly (tuple, ``Path``, enum, float, frozen
  mapping, nested model), and the original model is never changed.
- Changes may be typed Python values (a ``Path``, an enum member, a tuple) or JSON
  forms (an enum's string value); they are validated in strict JSON mode, so a string
  for an int fails with the field path, and model validators run again.
- A key that is not a field raises ``ConfigurationValidationError`` listing it; a value
  that cannot be serialised raises ``ConfigurationParseError``.
"""

from pathlib import Path

import pytest
from pydantic import Field, model_validator

from base_harness.config import FrozenMapping, HarnessSettings, ImmutableMapping, updated_settings
from base_harness.errors import ConfigurationParseError, ConfigurationValidationError
from base_harness.types import EffortLevel


class CachingSettings(HarnessSettings):
    enabled: bool = Field(default=True, description="Whether prompt caching is on.")
    time_to_live: str = Field(default="5m", description="Cache lifetime.")


class ModelSettings(HarnessSettings):
    model_identifier: str
    effort: EffortLevel = Field(default=EffortLevel.LOW, description="Model effort.")
    max_output_tokens: int = Field(default=4000, description="Output token cap.")
    streaming: bool = Field(default=False, description="Whether responses stream.")
    temperature: float = Field(default=1.0, description="Sampling temperature.")
    stop_words: tuple[str, ...] = Field(default=(), description="Stop sequences.")
    workspace: Path | None = Field(default=None, description="None means no workspace.")
    headers: FrozenMapping[str, str] = Field(default=ImmutableMapping(), description="Extra.")
    caching: CachingSettings = Field(default=CachingSettings(), description="Caching.")

    @model_validator(mode="after")
    def _long_outputs_need_streaming(self) -> "ModelSettings":
        if self.max_output_tokens > 16000 and not self.streaming:
            raise ValueError("max_output_tokens above 16000 requires streaming")
        return self


ORIGINAL = ModelSettings(
    model_identifier="claude-opus-5-5",
    effort=EffortLevel.HIGH,
    temperature=0.5,
    stop_words=("END",),
    workspace=Path("data/work"),
    headers={"team": "sales", "tier": "gold"},
    caching=CachingSettings(enabled=False, time_to_live="1h"),
)


def test_a_nested_model_is_replaced_not_merged() -> None:
    updated = updated_settings(ORIGINAL, {"caching": {"enabled": True}})

    assert updated.caching == CachingSettings(enabled=True, time_to_live="5m")
    assert ORIGINAL.caching == CachingSettings(enabled=False, time_to_live="1h")


def test_a_mapping_field_becomes_exactly_the_given_mapping() -> None:
    updated = updated_settings(ORIGINAL, {"headers": {"team": "finance"}})

    assert updated.headers == {"team": "finance"}


def test_unchanged_fields_keep_their_exact_values() -> None:
    updated = updated_settings(ORIGINAL, {"model_identifier": "claude-haiku-4-5"})

    assert updated.model_identifier == "claude-haiku-4-5"
    for field_name in ModelSettings.model_fields.keys() - {"model_identifier"}:
        original_value = getattr(ORIGINAL, field_name)
        updated_value = getattr(updated, field_name)

        assert updated_value == original_value, field_name
        assert type(updated_value) is type(original_value), field_name


def test_enum_string_is_accepted_and_wrong_types_fail_strictly() -> None:
    assert updated_settings(ORIGINAL, {"effort": "max"}).effort is EffortLevel.MAX

    with pytest.raises(ConfigurationValidationError) as caught:
        updated_settings(ORIGINAL, {"max_output_tokens": "8000"})

    assert caught.value.details["field_paths"] == "max_output_tokens"


def test_model_validators_run_again() -> None:
    with pytest.raises(ConfigurationValidationError, match="requires streaming"):
        updated_settings(ORIGINAL, {"max_output_tokens": 32000})


def test_unknown_fields_are_rejected_before_validation() -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        updated_settings(ORIGINAL, {"efort": "max", "caching.enabled": True})

    assert caught.value.message.splitlines() == [
        "Configuration in update of ModelSettings is invalid:",
        "- efort: not a field of ModelSettings",
        "- caching.enabled: not a field of ModelSettings",
    ]


def test_typed_python_values_are_accepted() -> None:
    updated = updated_settings(
        ORIGINAL,
        {"workspace": Path("elsewhere"), "effort": EffortLevel.MAX, "stop_words": ("STOP",)},
    )

    assert updated.workspace == Path("elsewhere")
    assert updated.effort is EffortLevel.MAX
    assert updated.stop_words == ("STOP",)


def test_values_that_cannot_become_json_are_rejected() -> None:
    with pytest.raises(ConfigurationParseError) as caught:
        updated_settings(ORIGINAL, {"workspace": object()})

    assert caught.value.details["field_path"] == "workspace"
