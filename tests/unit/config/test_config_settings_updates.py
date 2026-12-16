"""Unit tests for ``base_harness.config.updated_settings`` (top-level field replacement).

Contract under test
-------------------
- A change replaces its top-level field wholesale: a nested model becomes exactly the
  model instance given (never merged with the old one), and a mapping field becomes
  exactly the given mapping.
- Unchanged fields keep their values exactly, read from attributes: tuple, ``Path``,
  enum, an infinite float and an excluded field (which a dump would lose), frozen
  mapping, nested model; the original model is never changed.
- Changes are validated in strict Python mode with no conversion: exact types are
  accepted (a ``Path``, an enum member, a tuple, an ``ImmutableMapping``); JSON forms
  and loose values (an enum's string, a list for a tuple, a string for an int or a
  ``Path``, an arbitrary object) fail with the field path, and model validators run
  again. Validation is strict even for a model type that is not strict itself.
- A key that is not a field raises ``ConfigurationValidationError`` listing it.
"""

from pathlib import Path

import pytest
from pydantic import BaseModel, Field, model_validator

from base_harness.config import (
    FrozenMapping,
    HarnessSettings,
    ImmutableMapping,
    updated_settings,
)
from base_harness.errors import ConfigurationValidationError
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
    audit_tag: str = Field(default="none", exclude=True, description="Never dumped.")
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
    temperature=float("inf"),
    audit_tag="kept",
    stop_words=("END",),
    workspace=Path("data/work"),
    headers={"team": "sales", "tier": "gold"},
    caching=CachingSettings(enabled=False, time_to_live="1h"),
)


def test_a_nested_model_is_replaced_not_merged() -> None:
    updated = updated_settings(ORIGINAL, {"caching": CachingSettings(enabled=True)})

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


@pytest.mark.parametrize(
    ("field_name", "loose_value"),
    [
        ("effort", "max"),
        ("stop_words", ["STOP"]),
        ("max_output_tokens", "8000"),
        ("workspace", "elsewhere"),
        ("workspace", object()),
    ],
)
def test_json_forms_and_loose_values_are_rejected(field_name: str, loose_value: object) -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        updated_settings(ORIGINAL, {field_name: loose_value})

    # A union field (``Path | None``) reports one path per member, all under the field.
    field_paths = caught.value.details["field_paths"]
    assert isinstance(field_paths, str)
    assert field_paths.startswith(field_name)


class LenientModel(BaseModel):
    count: int


def test_validation_is_strict_for_any_model_type() -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        updated_settings(LenientModel(count=1), {"count": "3"})

    assert caught.value.details["field_paths"] == "count"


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
        {
            "workspace": Path("elsewhere"),
            "effort": EffortLevel.MAX,
            "stop_words": ("STOP",),
            "headers": ImmutableMapping({"team": "ops"}),
        },
    )

    assert updated.workspace == Path("elsewhere")
    assert updated.effort is EffortLevel.MAX
    assert updated.stop_words == ("STOP",)
    assert updated.headers == {"team": "ops"}
